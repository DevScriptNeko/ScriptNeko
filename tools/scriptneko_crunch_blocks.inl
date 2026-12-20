// SPDX-License-Identifier: GPL-3.0-only
// Original ScriptNeko extension to the separately ZLIB-licensed Unity Crunch.
// Imports native BC1/BC3 codebook values exactly; never quantizes source blocks.
// The entropy-packing orchestration follows upstream crn_comp.cpp, copyright
// (c) 2010-2016 Richard Geldreich, Jr. and Binomial LLC, under ZLIB.
// The complete upstream notice accompanies the helper and corresponding source.
#include "crn_hash_map.h"
namespace crnd {
extern const uint8 g_dxt1_to_linear[4];
extern const uint8 g_dxt5_to_linear[8];
}

namespace crnlib {
template<class T> static uint16 sn_book(crnlib::hash_map<T,uint16>& seen,crnlib::vector<T>& values,T value) {
    typename crnlib::hash_map<T,uint16>::iterator at=seen.find(value);
    if(at!=seen.end()) return at->second;
    if(values.size()>=8192) return 65535;
    uint16 id=static_cast<uint16>(values.size());values.push_back(value);seen.insert(value,id);return id;
}

bool crn_comp::scriptneko_pack_blocks(const crn_comp_params& params,const uint8* source,uint32 bytes) {
    clear();m_pParams=&params;
    if(!source || params.m_faces!=1 || (params.m_format!=cCRNFmtDXT1 && params.m_format!=cCRNFmtDXT5)) return false;
    m_has_comp[cColor]=true;m_has_comp[cAlpha0]=params.m_format==cCRNFmtDXT5;
    const uint stride=m_has_comp[cAlpha0]?16:8;
    uint64 expected=0;
    for(uint l=0;l<params.m_levels;l++) expected+=uint64((math::maximum(1U,params.m_width>>l)+3)/4)*((math::maximum(1U,params.m_height>>l)+3)/4)*stride;
    if(expected!=bytes) return false;
    crnlib::hash_map<uint32,uint16> ce,cs,ae;
    crnlib::hash_map<uint64,uint16> as;
    m_levels.resize(params.m_levels);
    uint cursor=0;
    for(uint l=0;l<params.m_levels;l++) {
        uint w=math::maximum(1U,params.m_width>>l),h=math::maximum(1U,params.m_height>>l);
        uint bw=(w+3)/4,bh=(h+3)/4,pw=(bw+1)&~1U,ph=(bh+1)&~1U;
        m_levels[l].first_block=m_total_blocks;m_levels[l].block_width=pw;m_levels[l].num_blocks=pw*ph;
        for(uint y=0;y<ph;y++) for(uint x=0;x<pw;x++) {
            const uint8* block=source+cursor+(math::minimum(y,bh-1)*bw+math::minimum(x,bw-1))*stride;
            const uint8* color=block+(stride==16?8:0);
            uint32 ends=uint32(color[0])|uint32(color[1])<<8|uint32(color[2])<<16|uint32(color[3])<<24;
            uint32 sels=0;
            for(uint p=0;p<16;p++) sels|=uint32(crnd::g_dxt1_to_linear[(color[4+p/4]>>(2*(p%4)))&3])<<(2*p);
            dxt_hc::endpoint_indices_details endpoint;
            dxt_hc::selector_indices_details selector;
            endpoint.color=sn_book(ce,m_color_endpoints,ends);selector.color=sn_book(cs,m_color_selectors,sels);
            if(endpoint.color==65535 || selector.color==65535) return false;
            if(stride==16) {
                uint32 alpha_ends=uint32(block[0])|uint32(block[1])<<8;
                uint64 raw=0,alpha_sels=0;
                for(uint b=0;b<6;b++) raw|=uint64(block[2+b])<<(8*b);
                for(uint p=0;p<16;p++) alpha_sels|=uint64(crnd::g_dxt5_to_linear[(raw>>(3*p))&7])<<(3*p);
                endpoint.alpha0=sn_book(ae,m_alpha_endpoints,alpha_ends);selector.alpha0=sn_book(as,m_alpha_selectors,alpha_sels);
                if(endpoint.alpha0==65535 || selector.alpha0==65535) return false;
            }
            // Explicit endpoint per block: no inferred neighbor references.
            endpoint.reference=0;m_endpoint_indices.push_back(endpoint);m_selector_indices.push_back(selector);
        }
        m_total_blocks+=pw*ph;cursor+=bw*bh*stride;
    }
    for(uint i=0;i<m_color_endpoints.size();i++) m_endpoint_remaping[0].push_back(static_cast<uint16>(i));
    for(uint i=0;i<m_color_selectors.size();i++) m_selector_remaping[0].push_back(static_cast<uint16>(i));
    if(!pack_color_endpoints(m_packed_color_endpoints,m_endpoint_remaping[0]) || !pack_color_selectors(m_packed_color_selectors,m_selector_remaping[0])) return false;
    if(m_has_comp[cAlpha0]) {
        for(uint i=0;i<m_alpha_endpoints.size();i++) m_endpoint_remaping[1].push_back(static_cast<uint16>(i));
        for(uint i=0;i<m_alpha_selectors.size();i++) m_selector_remaping[1].push_back(static_cast<uint16>(i));
        if(!pack_alpha_endpoints(m_packed_alpha_endpoints,m_endpoint_remaping[1]) || !pack_alpha_selectors(m_packed_alpha_selectors,m_selector_remaping[1])) return false;
    }
    for(uint pass=0;pass<2;pass++) {
        for(uint l=0;l<m_levels.size();l++) {
            symbol_codec codec;codec.start_encoding(2*1024*1024);
            if(!pack_blocks(l,!pass&&!l,pass?&codec:NULL,&m_endpoint_remaping[0],&m_selector_remaping[0],m_has_comp[cAlpha0]?&m_endpoint_remaping[1]:NULL,m_has_comp[cAlpha0]?&m_selector_remaping[1]:NULL)) return false;
            codec.stop_encoding(false);
            if(pass) m_packed_blocks[l].swap(codec.get_encoding_buf());
        }
        if(!pass) {
            if(!m_reference_dm.init(true,m_reference_hist,16)) return false;
            for(uint i=0;i<2;i++) {
                if(m_endpoint_index_hist[i].size() && !m_endpoint_index_dm[i].init(true,m_endpoint_index_hist[i],16)) return false;
                if(m_selector_index_hist[i].size() && !m_selector_index_dm[i].init(true,m_selector_index_hist[i],16)) return false;
            }
        }
    }
    return pack_data_models() && create_comp_data();
}
} // namespace crnlib
