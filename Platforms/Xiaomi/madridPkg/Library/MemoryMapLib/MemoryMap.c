#include <Library/MemoryMapLib.h>
#include "VirtMap.h"

// QEMU virt only. No SM8975 DDR assumptions or physical storage mappings.
STATIC EFI_MEMORY_REGION_DESCRIPTOR mMap[] = {
  {"Virt_GicD", MAP_Virt_GicD, AddDev, MMAP_IO, UNCACHEABLE, MmIO, DEVICE},
  {"Virt_GicR", MAP_Virt_GicR, AddDev, MMAP_IO, UNCACHEABLE, MmIO, DEVICE},
  {"Virt_PL011", MAP_Virt_PL011, AddDev, MMAP_IO, UNCACHEABLE, MmIO, DEVICE},
  {"UEFI_FD", MAP_UEFI_FD, AddMem, SYS_MEM, SYS_MEM_CAP, BsCode, WRITE_BACK},
  {"UEFI_Stack", MAP_UEFI_Stack, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK},
  {"Madrid_Fdt", MAP_Madrid_Fdt, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK},
  {"EarlyLog", MAP_EarlyLog, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK},
  {"TestInitrd", MAP_TestInitrd, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK},
  {"PackedInitrd", MAP_PackedInitrd, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK},
  {"DXE_Heap", MAP_DXE_Heap, AddMem, SYS_MEM, SYS_MEM_CAP, Conv, WRITE_BACK},
  {"XnuInitrd", MAP_XnuInitrd, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK},
  {"VirtMailbox", MAP_VirtMailbox, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK}
};

VOID
GetMemoryMap (EFI_MEMORY_REGION_DESCRIPTOR **Map, UINT8 *Count)
{
  *Map = mMap;
  *Count = ARRAY_SIZE (mMap);
}
