#include <Uefi.h>
#include <Protocol/BlockIo.h>
#include <Protocol/DevicePath.h>
#include <Library/BaseMemoryLib.h>
#include <Library/UefiBootServicesTableLib.h>

BOOLEAN CheckRamDisk (VOID);

// Expect exactly one producer in the virtual machine.
BOOLEAN
CheckRamDisk (VOID)
{
  STATIC CONST EFI_GUID Vendor = {
    0xa9c6827c, 0x1bd8, 0x410c, { 0x88, 0x5a, 0xc4, 0x65, 0x00, 0xf7, 0xd8, 0x36 }
  };
  EFI_HANDLE Handle;
  UINTN Size = sizeof (Handle);
  EFI_BLOCK_IO_PROTOCOL *Io;
  VENDOR_DEVICE_PATH *Path;
  UINT8 Data[4096];

  if (EFI_ERROR (gBS->LocateHandle (ByProtocol, &gEfiBlockIoProtocolGuid, NULL, &Size, &Handle)) ||
      Size != sizeof (Handle) ||
      EFI_ERROR (gBS->HandleProtocol (Handle, &gEfiBlockIoProtocolGuid, (VOID **)&Io)) ||
      EFI_ERROR (gBS->HandleProtocol (Handle, &gEfiDevicePathProtocolGuid, (VOID **)&Path)) ||
      Path->Header.Type != HARDWARE_DEVICE_PATH || Path->Header.SubType != HW_VENDOR_DP ||
      Path->Header.Length[0] != sizeof (*Path) || Path->Header.Length[1] != 0 ||
      !CompareGuid (&Path->Guid, &Vendor)) {
    return FALSE;
  }
  EFI_BLOCK_IO_MEDIA *Media = Io->Media;
  if (Media == NULL || !Media->ReadOnly || !Media->MediaPresent ||
      Media->BlockSize != 512 || Media->LastBlock != 7 || Media->IoAlign != 1) {
    return FALSE;
  }
  UINT32 Id = Media->MediaId;
  if (Io->ReadBlocks (Io, Id, 0, sizeof (Data), Data) != EFI_SUCCESS) {
    return FALSE;
  }
  for (UINTN I = 0; I < sizeof (Data); ++I) {
    if (Data[I] != 1 + I / 512) {
      return FALSE;
    }
  }
  // Only the synthetic RAM device identified above is eligible.
  ZeroMem (Data, sizeof (Data));
  if (Io->ReadBlocks (Io, Id + 1, 0, 512, Data) != EFI_MEDIA_CHANGED ||
      Io->ReadBlocks (Io, Id, 0, 511, Data) != EFI_BAD_BUFFER_SIZE ||
      Io->ReadBlocks (Io, Id, 7, 1024, Data) != EFI_INVALID_PARAMETER ||
      Io->ReadBlocks (Io, Id, 8, 512, Data) != EFI_INVALID_PARAMETER ||
      Io->WriteBlocks (Io, Id, 7, 512, Data) != EFI_WRITE_PROTECTED ||
      Io->ReadBlocks (Io, Id, 7, 512, Data) != EFI_SUCCESS) {
    return FALSE;
  }
  for (UINTN I = 0; I < 512; ++I) {
    if (Data[I] != 8) {
      return FALSE;
    }
  }
  return TRUE;
}
