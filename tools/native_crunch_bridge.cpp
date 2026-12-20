// SPDX-License-Identifier: GPL-3.0-only
// Original bounded C ABI around the separately licensed Unity Crunch library.
#include <stdint.h>
#include <string.h>
#include "crnlib.h"
#include "crn_defs.h"
#include "crn_core.h"
#include "crn_comp.h"

#ifdef _WIN32
#define SN_EXPORT extern "C" __declspec(dllexport)
#else
#define SN_EXPORT extern "C" __attribute__((visibility("default")))
#endif

static bool info(const void* data, uint32_t size, crnd::crn_texture_info& t) {
    if (!data || size < 64 || size > 128u * 1024u * 1024u) return false;
    crnd::crn_file_info f;
    if (!crnd::crnd_validate_file(data,size,&f) || f.m_actual_data_size != size
        || !crnd::crnd_get_texture_info(data,size,&t)) return false;
    if (t.m_faces != 1 || !t.m_width || t.m_width>8192 || !t.m_height || t.m_height>8192
        || !t.m_levels || t.m_levels>14 || (t.m_format!=cCRNFmtDXT1 && t.m_format!=cCRNFmtDXT5)) return false;
    uint64_t total=0;
    for(uint32_t i=0;i<t.m_levels;i++) {
        uint32_t w=t.m_width>>i, h=t.m_height>>i;
        total += uint64_t(w?w:1)*(h?h:1);
    }
    return total<=32u*1024u*1024u;
}

SN_EXPORT int sn_crunch_info(const void* data,uint32_t size,uint32_t* output) {
    crnd::crn_texture_info t;
    if (!output || !info(data,size,t)) return 0;
    output[0]=t.m_width;output[1]=t.m_height;output[2]=t.m_levels;
    output[3]=t.m_format;output[4]=t.m_userdata0;output[5]=t.m_userdata1;
    return 1;
}

SN_EXPORT int sn_crunch_unpack(const void* data,uint32_t size,uint32_t level,void* output,uint32_t capacity) {
    crnd::crn_texture_info t;
    if (!output || !info(data,size,t) || level>=t.m_levels) return 0;
    uint32_t w=t.m_width>>level,h=t.m_height>>level;
    w=w?w:1;h=h?h:1;
    uint32_t pitch=((w+3)/4)*t.m_bytes_per_block;
    uint32_t needed=pitch*((h+3)/4);
    if (capacity!=needed) return 0;
    crnd::crnd_unpack_context ctx=crnd::crnd_unpack_begin(data,size);
    if (!ctx) return 0;
    void* dst=output;
    bool ok=crnd::crnd_unpack_level(ctx,&dst,capacity,pitch,level);
    crnd::crnd_unpack_end(ctx);
    return ok?1:0;
}

SN_EXPORT void* sn_crunch_encode(const uint32_t* rgba,uint32_t bytes,uint32_t w,uint32_t h,uint32_t levels,
                                uint32_t format,uint32_t userdata0,uint32_t userdata1,uint32_t* size) {
#ifdef SN_CRUNCH_EXACT_ONLY
    return NULL;
#else
    if (!rgba || !size || !w || w>8192 || !h || h>8192 || !levels || levels>14
        || (format!=0 && format!=2)) return NULL;
    uint64_t count=0;
    crn_comp_params p;
    p.m_width=w;p.m_height=h;p.m_levels=levels;p.m_format=static_cast<crn_format>(format);
    p.m_userdata0=userdata0;p.m_userdata1=userdata1;
    p.m_num_helper_threads=1;
    p.m_quality_level=cCRNMaxQualityLevel;
    for (uint32_t i=0;i<levels;i++) {
        p.m_pImages[0][i]=rgba+count;
        count+=uint64_t(w?w:1)*(h?h:1);w>>=1;h>>=1;
    }
    if (count>32u*1024u*1024u || count*4!=bytes) return NULL;
    crn_uint32 output_size=0;
    void* out=crn_compress(p,output_size);
    if (!out || !output_size || output_size>128u*1024u*1024u) {
        if (out) crn_free_block(out);
        return NULL;
    }
    *size=output_size;
    return out;
#endif
}

SN_EXPORT uint32_t sn_crunch_features() {
#ifdef SN_CRUNCH_EXACT_ONLY
    return 1;
#else
    return 3;
#endif
}

SN_EXPORT void sn_crunch_free(void* allocation) { crn_free_block(allocation); }

SN_EXPORT void* sn_crunch_pack(const void* blocks,uint32_t bytes,uint32_t w,uint32_t h,uint32_t levels,
                              uint32_t format,uint32_t userdata0,uint32_t userdata1,uint32_t* size) {
    if(!blocks || !size || !w || w>8192 || !h || h>8192 || !levels || levels>14 || (format!=0 && format!=2) || bytes>128u*1024u*1024u) return NULL;
    crn_comp_params p;p.m_width=w;p.m_height=h;p.m_levels=levels;p.m_format=static_cast<crn_format>(format);
    p.m_userdata0=userdata0;p.m_userdata1=userdata1;
    crnlib::crn_comp comp;
    if(!comp.scriptneko_pack_blocks(p,static_cast<const crnlib::uint8*>(blocks),bytes)) return NULL;
    *size=comp.get_comp_data_size();
    if(!*size || *size>128u*1024u*1024u) return NULL;
    void* result=crnlib::crnlib_malloc(*size);
    if(result) memcpy(result,comp.get_comp_data_ptr(),*size);
    return result;
}
