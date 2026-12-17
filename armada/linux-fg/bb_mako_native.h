// SPDX-License-Identifier: MIT
#pragma once
#include <vulkan/vulkan_core.h>
#include <stddef.h>
#ifdef __cplusplus
extern "C" {
#endif
// Caller owns the VkDevice, serializes queue submissions, waits for source and
// previous output use, and destroys this context before destroying the device.
__attribute__((visibility("default"))) void* bb_mako_create(
    PFN_vkGetInstanceProcAddr gipa, VkInstance instance, VkPhysicalDevice physical,
    VkDevice device, VkQueue queue, uint32_t family, uint32_t w, uint32_t h,
    const char* model, int half, char* err, size_t errlen);
__attribute__((visibility("default"))) int bb_mako_frame(void* context,
    VkImage source, VkImage* generated, char* err, size_t errlen);
__attribute__((visibility("default"))) void bb_mako_destroy(void* context);
#ifdef __cplusplus
}
#endif
