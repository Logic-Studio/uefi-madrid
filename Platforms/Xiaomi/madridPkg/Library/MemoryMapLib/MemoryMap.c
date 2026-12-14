#include <Library/MemoryMapLib.h>

// QEMU virt only. No SM8975 DDR assumptions or physical storage mappings.
STATIC EFI_MEMORY_REGION_DESCRIPTOR mMap[] = {
  {"Virt_PL011", 0x09000000, 0x1000, AddDev, MMAP_IO, UNCACHEABLE, MmIO, DEVICE},
  {"UEFI_FD", 0x41000000, 0x200000, AddMem, SYS_MEM, SYS_MEM_CAP, BsCode, WRITE_BACK},
  {"UEFI_Stack", 0x41200000, 0x40000, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK},
  {"Madrid_Fdt", 0x41300000, 0x10000, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK},
  {"DXE_Heap", 0x42000000, 0x0e000000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv, WRITE_BACK}
};

VOID
GetMemoryMap (EFI_MEMORY_REGION_DESCRIPTOR **Map, UINT8 *Count)
{
  *Map = mMap;
  *Count = ARRAY_SIZE (mMap);
}
