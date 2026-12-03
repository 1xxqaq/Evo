/* 用 MSYS2 的 gcc 重新编 OBS 的 N 卡插件（obs-nvenc）时强制带上的头文件（tools/obs_lite.py 的 build_nvenc，2026-12-03）。

   OBS 官方用 MSVC 编。libobs/util/threading-windows.h 用了几个只有 MSVC 才有的内建函数（读写一个变量、原子交换），
   gcc 没有，这里补上同样意思的写法；OBS 的源码一行不改。只在 gcc 下生效。 */
#pragma once
#if defined(__GNUC__) && !defined(_MSC_VER)
#include <stdint.h>
#define __iso_volatile_load8(p) (*(const volatile char *)(p))
#define __iso_volatile_load32(p) (*(const volatile int32_t *)(p))
#define __iso_volatile_store8(p, v) (*(volatile char *)(p) = (v))
#define __iso_volatile_store32(p, v) (*(volatile int32_t *)(p) = (v))
static inline char _InterlockedExchange8(volatile char *p, char v)
{
	return __atomic_exchange_n(p, v, __ATOMIC_SEQ_CST);
}
#endif
