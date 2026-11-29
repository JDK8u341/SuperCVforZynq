#ifndef SUPERCV_OSCILLATOR_VERIFY_H
#define SUPERCV_OSCILLATOR_VERIFY_H
#include <stdint.h>

/* Independent forward evolution of the emitted phase-zero grid and one-cell
   vacuum halo. Invalid phase words or period aliases must never escape. */
static inline int verify_oscillator(const uint8_t *table,unsigned w,unsigned h,unsigned p,
                    unsigned statorless,uint64_t on,uint64_t off,uint64_t seed) {
    if(w<1 || w>8 || h<1 || h>8 || p<1 || p>4 || !seed || (seed&on)!=on || (seed&off))return -1;
    uint64_t state=seed,common=seed;
    uint32_t mask=(1u<<w)-1;
    for(unsigned t=1;t<=p;t++) {
        uint16_t rows[12]={0};
        for(unsigned y=0;y<h;y++) {
            unsigned row=(state>>(8*y))&255;
            if(row&~mask)return -1;
            rows[y+2]=row<<2;
        }
        if(h<8 && (state>>(8*h)))return -1;
        uint64_t next=0;
        for(unsigned y=0;y<h+2;y++) {
            unsigned top=rows[y],mid=rows[y+1],bot=rows[y+2];
            unsigned row=0;
            for(unsigned x=0;x<w+2;x++,top>>=1,mid>>=1,bot>>=1)
                row|=(unsigned)table[(top&7)|((mid&7)<<3)|((bot&7)<<6)]<<x;
            if(!row)continue;
            if(y==0 || y==h+1 || (row&~(mask<<1)))return -1;
            next|=(uint64_t)(row>>1)<<(8*(y-1));
        }
        if((next==seed)!=(t==p))return -1;
        common&=next;
        state=next;
    }
    return statorless && common ? -1 : 0;
}

#endif
