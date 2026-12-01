/* SPDX-License-Identifier: MIT */
/* The math an effect may use: everything here is single precision, inline and needs no library
 * (spec/01-source-api.md). Compilers may still call memset, memcpy and memmove, which every target provides.
 */
#ifndef VFX_MATH_H
#define VFX_MATH_H

#include <stdint.h>

#define VFX_PI      3.14159265358979f
#define VFX_TWO_PI  6.28318530717959f

static inline float vfx_minf(float a, float b) { return a < b ? a : b; }
static inline float vfx_maxf(float a, float b) { return a > b ? a : b; }
static inline float vfx_clampf(float x, float lo, float hi) { return x < lo ? lo : x > hi ? hi : x; }
static inline float vfx_absf(float x) { return x < 0.0f ? -x : x; }

/* sin(2 pi t) for any |t| < 2^23, error below 1e-6 */
static inline float vfx_sin01(float t)
{
    t -= (float)(int32_t)t;
    if (t >= 0.5f) t -= 1.0f;
    if (t < -0.5f) t += 1.0f;
    if (t > 0.25f) t = 0.5f - t;
    if (t < -0.25f) t = -0.5f - t;
    float x = VFX_TWO_PI * t, x2 = x * x;
    return x * (1.0f - x2 * (1.0f / 6 - x2 * (1.0f / 120 - x2 * (1.0f / 5040 - x2 * (1.0f / 362880
           - x2 * (1.0f / 39916800))))));
}

static inline float vfx_cos01(float t) { return vfx_sin01(t + 0.25f); }

/* 2^x, relative error below 1e-4 */
static inline float vfx_exp2f(float x)
{
    if (x < -126.0f) return 0.0f;
    if (x > 127.0f) x = 127.0f;
    int32_t i = (int32_t)x;
    if ((float)i > x) i--;
    float f = x - (float)i;
    float p = 1.0f + f * (0.69314718f + f * (0.24022651f + f * (0.05550411f + f * (0.00961813f + f * 0.00133336f))));
    union { float f; uint32_t u; } v;
    v.u = (uint32_t)(i + 127) << 23;
    return p * v.f;
}

/* log2 x, error about 1e-5; x <= 0 gives -127 */
static inline float vfx_log2f(float x)
{
    if (!(x > 0.0f)) return -127.0f;
    union { float f; uint32_t u; } v = { x };
    int e = (int)((v.u >> 23) & 0xff) - 127;
    v.u = (v.u & 0x007fffffu) | 0x3f800000u;
    float t = (v.f - 1.0f) / (v.f + 1.0f), t2 = t * t;
    float ln = 2.0f * t * (1.0f + t2 * (0.33333333f + t2 * (0.2f + t2 * (0.14285714f + t2 * 0.11111111f))));
    return (float)e + ln * 1.44269504f;
}

static inline float vfx_db_to_gain(float db) { return vfx_exp2f(db * 0.16609640f); }      /* 10^(db / 20) */
static inline float vfx_gain_to_db(float g)  { return 6.02059991f * vfx_log2f(g); }

/* square root; x <= 0 gives 0 */
static inline float vfx_sqrtf(float x)
{
    if (!(x > 0.0f)) return 0.0f;
    union { float f; uint32_t u; } v = { x };
    v.u = (v.u >> 1) + 0x1fbd1df5u;
    for (int i = 0; i < 3; i++) v.f = 0.5f * (v.f + x / v.f);
    return v.f;
}

/* smooth saturation, tanh-like, odd, |result| <= 1 */
static inline float vfx_softclip(float x)
{
    x = vfx_clampf(x, -3.0f, 3.0f);
    return x * (27.0f + x * x) / (27.0f + 9.0f * x * x);
}

/* one-pole coefficient c for a time constant in ms at `rate`: y = x + (y - x) * c */
static inline float vfx_pole(float ms, float rate)
{
    return ms <= 0.0f ? 0.0f : vfx_exp2f(-1442.69504f / (ms * rate));
}

#endif
