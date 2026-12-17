// SPDX-License-Identifier: MIT
// Native Linux adapter for Bloodframe's portable MAKO runtime. No AHardwareBuffer.
#include "runtime.hpp"
#include "bb_mako_native.h"
#include <algorithm>
#include <array>
#include <cstdio>
#include <memory>
#include <stdexcept>
using namespace Bloodframe::Mako;
namespace {
void error(char* out,size_t n,const char* msg) { if(out && n) std::snprintf(out,n,"%s",msg); }
struct Image {
    VkImage image{};
    VkDeviceMemory memory{};
    VkImageView view{};
    Frame frame() const { return {image,view}; }
};
struct Context {
    VkPhysicalDevice physical{};
    VkDevice device{};
    uint32_t w{},h{},index{};
    bool history{}, initialized{};
    std::array<Image,2> input{};
    Image output{};
    std::unique_ptr<Runtime> runtime;
    ~Context() {
        // Caller holds the queue lock. On timeout keep GPU objects alive rather than free in-use memory.
        if (runtime) {
            try { if (!runtime->wait(2000000000ull)) { runtime.release(); return; } }
            catch (...) {}
            runtime.reset();
        }
        auto destroy=[&](Image& i) {
            if(i.view) vkDestroyImageView(device,i.view,nullptr);
            if(i.image) vkDestroyImage(device,i.image,nullptr);
            if(i.memory) vkFreeMemory(device,i.memory,nullptr);
        };
        for(auto& i:input) destroy(i);
        destroy(output);
    }
    void make(Image& i) {
        VkImageCreateInfo ci{VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO};
        ci.imageType=VK_IMAGE_TYPE_2D; ci.format=VK_FORMAT_R8G8B8A8_UNORM;
        ci.extent={w,h,1}; ci.mipLevels=ci.arrayLayers=1;
        ci.samples=VK_SAMPLE_COUNT_1_BIT; ci.tiling=VK_IMAGE_TILING_OPTIMAL;
        ci.usage=VK_IMAGE_USAGE_STORAGE_BIT|VK_IMAGE_USAGE_SAMPLED_BIT|
                 VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT;
        check(vkCreateImage(device,&ci,nullptr,&i.image),"native MAKO image");
        VkMemoryRequirements req{};vkGetImageMemoryRequirements(device,i.image,&req);
        VkPhysicalDeviceMemoryProperties props{};vkGetPhysicalDeviceMemoryProperties(physical,&props);
        uint32_t type=UINT32_MAX;
        for(uint32_t n=0;n<props.memoryTypeCount;++n)
            if((req.memoryTypeBits&(1u<<n)) && (props.memoryTypes[n].propertyFlags&VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT)) {type=n;break;}
        if(type==UINT32_MAX) throw std::runtime_error("native MAKO: no device-local image memory");
        VkMemoryAllocateInfo ai{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO};ai.allocationSize=req.size;ai.memoryTypeIndex=type;
        check(vkAllocateMemory(device,&ai,nullptr,&i.memory),"native MAKO allocate");
        check(vkBindImageMemory(device,i.image,i.memory,0),"native MAKO bind");
        VkImageViewCreateInfo vi{VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO};
        vi.image=i.image;vi.viewType=VK_IMAGE_VIEW_TYPE_2D;vi.format=ci.format;
        vi.subresourceRange={VK_IMAGE_ASPECT_COLOR_BIT,0,1,0,1};
        check(vkCreateImageView(device,&vi,nullptr,&i.view),"native MAKO image view");
    }
    static void barrier(VkCommandBuffer cmd,VkImage image,VkImageLayout old_layout,
                        VkImageLayout layout,VkAccessFlags src,VkAccessFlags dst) {
        VkImageMemoryBarrier b{VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER};
        b.srcAccessMask=src;b.dstAccessMask=dst;b.oldLayout=old_layout;b.newLayout=layout;
        b.srcQueueFamilyIndex=b.dstQueueFamilyIndex=VK_QUEUE_FAMILY_IGNORED;
        b.image=image;b.subresourceRange={VK_IMAGE_ASPECT_COLOR_BIT,0,1,0,1};
        vkCmdPipelineBarrier(cmd,VK_PIPELINE_STAGE_ALL_COMMANDS_BIT,VK_PIPELINE_STAGE_ALL_COMMANDS_BIT,0,0,nullptr,0,nullptr,1,&b);
    }
};
}
extern "C" void* bb_mako_create(PFN_vkGetInstanceProcAddr gipa,VkInstance instance,
    VkPhysicalDevice physical,VkDevice device,VkQueue queue,uint32_t family,uint32_t w,uint32_t h,
    const char* model,int half,char* err,size_t errlen) {
    try {
        if(!gipa||!model||!*model||w<2||h<2) throw std::runtime_error("native MAKO: invalid setup");
        auto weights=readModel(model);
        volkInitializeCustom(gipa);volkLoadInstance(instance);volkLoadDevice(device);
        VkFormatProperties format{};vkGetPhysicalDeviceFormatProperties(physical,VK_FORMAT_R8G8B8A8_UNORM,&format);
        constexpr auto features=VK_FORMAT_FEATURE_STORAGE_IMAGE_BIT|VK_FORMAT_FEATURE_SAMPLED_IMAGE_BIT|
                                VK_FORMAT_FEATURE_BLIT_DST_BIT|VK_FORMAT_FEATURE_BLIT_SRC_BIT;
        if((format.optimalTilingFeatures&features)!=features) throw std::runtime_error("native MAKO: RGBA8 format unsupported");
        auto c=std::make_unique<Context>();c->physical=physical;c->device=device;c->w=w;c->h=h;
        for(auto& i:c->input)c->make(i);
        c->make(c->output);
        Options options;options.flow=0.75f;options.performance=true;options.half=half!=0;options.syncFd=false;
        std::array<Frame,1> outputs{c->output.frame()};
        c->runtime=std::make_unique<Runtime>(physical,device,queue,family,weights,w,h,
              std::array<Frame,2>{c->input[0].frame(),c->input[1].frame()},outputs,options);
        return c.release();
    } catch(const std::exception& e){error(err,errlen,e.what());return nullptr;}
      catch(...){error(err,errlen,"native MAKO: unknown setup failure");return nullptr;}
}
extern "C" int bb_mako_frame(void* opaque,VkImage source,VkImage* generated,char* err,size_t errlen) {
    try {
        auto& c=*static_cast<Context*>(opaque);*generated=VK_NULL_HANDLE;
        const bool previous=c.history;
        std::array<float,1> midpoint{0.5f};
        auto before=[&](VkCommandBuffer cmd) {
            if(!c.initialized) {
                for(auto& i:c.input) Context::barrier(cmd,i.image,VK_IMAGE_LAYOUT_UNDEFINED,VK_IMAGE_LAYOUT_GENERAL,0,VK_ACCESS_SHADER_READ_BIT);
                Context::barrier(cmd,c.output.image,VK_IMAGE_LAYOUT_UNDEFINED,VK_IMAGE_LAYOUT_GENERAL,0,VK_ACCESS_SHADER_WRITE_BIT);
            }
            auto& in=c.input[c.index];
            Context::barrier(cmd,source,VK_IMAGE_LAYOUT_GENERAL,VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,VK_ACCESS_MEMORY_WRITE_BIT,VK_ACCESS_TRANSFER_READ_BIT);
            Context::barrier(cmd,in.image,VK_IMAGE_LAYOUT_GENERAL,VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL,VK_ACCESS_SHADER_READ_BIT,VK_ACCESS_TRANSFER_WRITE_BIT);
            VkImageBlit blit{};blit.srcSubresource=blit.dstSubresource={VK_IMAGE_ASPECT_COLOR_BIT,0,0,1};
            blit.srcOffsets[1]=blit.dstOffsets[1]={int32_t(c.w),int32_t(c.h),1};
            vkCmdBlitImage(cmd,source,VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,in.image,VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL,1,&blit,VK_FILTER_NEAREST);
            Context::barrier(cmd,in.image,VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL,VK_IMAGE_LAYOUT_GENERAL,VK_ACCESS_TRANSFER_WRITE_BIT,VK_ACCESS_SHADER_READ_BIT);
            Context::barrier(cmd,source,VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,VK_IMAGE_LAYOUT_GENERAL,VK_ACCESS_TRANSFER_READ_BIT,VK_ACCESS_MEMORY_READ_BIT|VK_ACCESS_MEMORY_WRITE_BIT);
            if(previous) Context::barrier(cmd,c.output.image,VK_IMAGE_LAYOUT_GENERAL,VK_IMAGE_LAYOUT_GENERAL,VK_ACCESS_TRANSFER_READ_BIT,VK_ACCESS_SHADER_WRITE_BIT);
        };
        auto times=previous?std::span<const float>(midpoint):std::span<const float>{};
        auto done=c.runtime->run(c.index,previous,times,-1,before,{});
        if(done.gpuSynced||!c.runtime->wait(2000000000ull)) throw std::runtime_error("native MAKO batch did not complete");
        c.initialized=true;c.history=true;c.index^=1;
        if(previous)*generated=c.output.image;
        return previous?1:0;
    } catch(const std::exception& e){error(err,errlen,e.what());return -1;}
      catch(...){error(err,errlen,"native MAKO: unknown frame failure");return -1;}
}
extern "C" void bb_mako_destroy(void* opaque) { delete static_cast<Context*>(opaque); }
