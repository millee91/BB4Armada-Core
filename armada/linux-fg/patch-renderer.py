#!/usr/bin/env python3
from pathlib import Path
import sys
root=Path(sys.argv[1])/'gpu/shadps4/video_core/renderer_vulkan'
h=root/'vk_presenter.h'; p=root/'vk_presenter.cpp'
def once(s,old,new):
    if s.count(old)!=1: raise SystemExit('MAKO unexpected anchor: '+old[:100])
    return s.replace(old,new,1)
s=h.read_text()
s=once(s,'class Rasterizer;\n','class Rasterizer;\n#ifndef __ANDROID__\nclass LinuxMako;\n#endif\n')
s=once(s,'    Swapchain swapchain;','''#ifndef __ANDROID__
    std::unique_ptr<LinuxMako> linux_mako;
#endif
    Swapchain swapchain;''')
h.write_text(s)
s=p.read_text()
s=once(s,'namespace Vulkan {\n','''#ifndef __ANDROID__
#include <dlfcn.h>
#include <cstdio>
#include <cstdlib>
#include "vk_driver_loader.h"
#include "bb_mako_native.h"
#endif

namespace Vulkan {

#ifndef __ANDROID__
// Same-device MAKO 2x; initially blocking for correctness. No Android WSI, FD
// import or second device. The optional module is loaded only when selected.
class LinuxMako {
    void* lib{};
    void* ctx{};
    decltype(&bb_mako_create) create{};
    decltype(&bb_mako_frame) frame{};
    decltype(&bb_mako_destroy) destroy{};
    const Instance& instance;
    u32 width{}, height{};
    u64 previous_tick{};
    bool failed{};
public:
    explicit LinuxMako(const Instance& i):instance(i) {}
    ~LinuxMako() { if(ctx && destroy) destroy(ctx); if(lib) dlclose(lib); }
    void ResetHistory() { width=height=0; }
    void Submitted(u64 tick) { previous_tick=tick; }
    vk::Image Process(Scheduler& scheduler, const Frame& source) {
        if(failed) return {};
        if(previous_tick) { scheduler.Wait(previous_tick); previous_tick=0; }
        if(source.ready_semaphore) {
            vk::SemaphoreWaitInfo info{.semaphoreCount=1,.pSemaphores=&source.ready_semaphore,.pValues=&source.ready_tick};
            if(instance.GetDevice().waitSemaphores(&info, 2'000'000'000) != vk::Result::eSuccess) {
                failed=true; std::printf("MAKO Linux: source wait failed; disabled\\n"); return {};
            }
        }
        std::scoped_lock lock{Scheduler::submit_mutex};
        char err[512]{};
        if(!lib) {
            lib=dlopen("libbbmako.so",RTLD_NOW|RTLD_LOCAL);
            if(lib) {
                create=reinterpret_cast<decltype(create)>(dlsym(lib,"bb_mako_create"));
                frame=reinterpret_cast<decltype(frame)>(dlsym(lib,"bb_mako_frame"));
                destroy=reinterpret_cast<decltype(destroy)>(dlsym(lib,"bb_mako_destroy"));
            }
            if(!create||!frame||!destroy) { failed=true; std::printf("MAKO Linux: module unavailable; disabled\\n");return {}; }
        }
        if(!ctx||width!=source.width||height!=source.height) {
            if(ctx) { destroy(ctx);ctx=nullptr; }
            const char* model=std::getenv("BB_MAKO_MODEL_DIR");
            ctx=create(reinterpret_cast<PFN_vkGetInstanceProcAddr>(bb_vk_get_instance_proc_addr()),
                static_cast<VkInstance>(instance.GetInstance()),static_cast<VkPhysicalDevice>(instance.GetPhysicalDevice()),
                static_cast<VkDevice>(instance.GetDevice()),static_cast<VkQueue>(instance.GetGraphicsQueue()),
                instance.GetGraphicsQueueFamilyIndex(),source.width,source.height,model,
                instance.IsShaderFloat16Enabled(),err,sizeof err);
            width=source.width;height=source.height;
            if(!ctx) { failed=true;std::printf("MAKO Linux: %s; disabled\\n",err);return {}; }
            std::printf("MAKO Linux: native same-device 2x, %ux%u (blocking reference)\\n",width,height);
        }
        VkImage out{};
        int rc=frame(ctx,static_cast<VkImage>(source.image),&out,err,sizeof err);
        if(rc<0) { failed=true;std::printf("MAKO Linux: %s; disabled\\n",err);return {}; }
        return rc>0?vk::Image{out}:vk::Image{};
    }
};
#endif
''')
s=once(s,'    const u32 num_images = swapchain.GetImageCount();\n#endif','''    const u32 num_images = swapchain.GetImageCount();
    if (const char* m=std::getenv("BB_NATIVE_MAKO"); m && m[0]=='1')
        linux_mako=std::make_unique<LinuxMako>(instance);
#endif''')
s=once(s,'    flip_scheduler.Finish();\n','''    flip_scheduler.Finish();
#ifndef __ANDROID__
    { std::scoped_lock lock{Scheduler::submit_mutex}; linux_mako.reset(); }
#endif
''')
s=once(s,'    if (!SubmitToSwapchain({.image = frame->image,','''#ifndef __ANDROID__
    // Keep movie frames and HDR out of the SDR frame interpolator. Restore
    // temporal history after a movie. The generated frame is presented first.
    if (linux_mako && is_game_frame && !is_reusing_frame) {
        if (frame->is_hdr || Libraries::AvPlayer::PlayingCount() > 0) {
            linux_mako->ResetHistory();
        } else {
            if (frame->ready_semaphore == draw_scheduler.GetWorkSemaphore()->Handle())
                draw_scheduler.WaitSubmitted(frame->ready_tick);
            if (const auto generated=linux_mako->Process(present_scheduler,*frame); generated) {
                if (SubmitToSwapchain({.image=generated,.width=frame->width,.height=frame->height})) {
                    linux_mako->Submitted(last_present_tick);
                    present_scheduler.WaitSubmitted(last_present_tick);
                    SendToApp();
                }
            }
        }
    }
#endif
    if (!SubmitToSwapchain({.image = frame->image,''')
s=once(s,': vk::AccessFlagBits::eColorAttachmentWrite,\n                .dstAccessMask = vk::AccessFlagBits::eTransferRead,',': (frame ? vk::AccessFlagBits::eColorAttachmentWrite : vk::AccessFlagBits::eShaderWrite),\n                .dstAccessMask = vk::AccessFlagBits::eTransferRead,')
s=once(s,': vk::AccessFlagBits::eColorAttachmentWrite,\n                .oldLayout = vk::ImageLayout::eTransferSrcOptimal,',': (frame ? vk::AccessFlagBits::eColorAttachmentWrite : vk::AccessFlagBits::eShaderWrite),\n                .oldLayout = vk::ImageLayout::eTransferSrcOptimal,')
p.write_text(s)
