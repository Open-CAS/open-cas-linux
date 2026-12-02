/*
 * Copyright(c) 2026 Unvertical
 * SPDX-License-Identifier: BSD-3-Clause
 */

#ifndef __CAS_BD_ABI_H__
#define __CAS_BD_ABI_H__

/*
 * Version of the interface of cas_bd to cas_cache - its exported functions
 * and the structures they take (disk.h, exp_obj.h, exp_obj_box.h). Bump it on
 * any change of them, including a field added to a structure.
 *
 * cas_bd survives an in-flight upgrade, and the new cas_cache is built
 * against the symvers of the loaded cas_bd, but with the headers of the new
 * one. The version is in the name of a symbol cas_bd exports and cas_cache
 * references, so a cas_cache doesn't build (modpost) nor load against a
 * cas_bd of another version.
 */
#define CAS_BD_ABI_VERSION 1

#define __CAS_BD_ABI_PASTE(a, b) a##b
#define _CAS_BD_ABI_PASTE(a, b) __CAS_BD_ABI_PASTE(a, b)

#define CAS_BD_ABI_SYMBOL _CAS_BD_ABI_PASTE(cas_bd_abi_v, CAS_BD_ABI_VERSION)

extern const int CAS_BD_ABI_SYMBOL;

#endif
