#include <Uefi.h>
#include <Protocol/DiskIo.h>
#include <Protocol/SimpleFileSystem.h>
#include <Protocol/BlockIo.h>
#include <Protocol/DevicePath.h>
#include <Library/BaseMemoryLib.h>
#include <Library/UefiBootServicesTableLib.h>

BOOLEAN CheckRamDisk (EFI_HANDLE *Disk);

// Expect exactly one producer in the virtual machine.
BOOLEAN
CheckRamDisk (EFI_HANDLE *Disk)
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
      Media->BlockSize != 512 || Media->LastBlock != 2047 || Media->IoAlign != 1) {
    return FALSE;
  }
  UINT32 Id = Media->MediaId;
  if (Io->ReadBlocks (Io, Id, 0, sizeof (Data), Data) != EFI_SUCCESS) {
    return FALSE;
  }
  if (Data[510] != 0x55 || Data[511] != 0xaa || CompareMem (Data + 54, "FAT12   ", 8)) {
    return FALSE;
  }
  *Disk = Handle;
  return Io->ReadBlocks (Io, Id + 1, 0, 512, Data) == EFI_MEDIA_CHANGED &&
         Io->ReadBlocks (Io, Id, 0, 511, Data) == EFI_BAD_BUFFER_SIZE &&
         Io->ReadBlocks (Io, Id, 2047, 1024, Data) == EFI_INVALID_PARAMETER &&
         Io->ReadBlocks (Io, Id, 2048, 512, Data) == EFI_INVALID_PARAMETER &&
         Io->ReadBlocks (Io, Id, 2047, 512, Data) == EFI_SUCCESS;
}

BOOLEAN CheckVolume (EFI_HANDLE Disk);

BOOLEAN
CheckVolume (EFI_HANDLE Disk)
{
  EFI_DISK_IO_PROTOCOL *Io;
  EFI_SIMPLE_FILE_SYSTEM_PROTOCOL *Fs;
  EFI_FILE_PROTOCOL *Root;
  EFI_FILE_PROTOCOL *File;
  UINT8 Bytes[512];
  UINTN Size = sizeof (Bytes);
  EFI_STATUS Status;

  if (EFI_ERROR (gBS->ConnectController (Disk, NULL, NULL, FALSE)) ||
      EFI_ERROR (gBS->HandleProtocol (Disk, &gEfiDiskIoProtocolGuid, (VOID **)&Io)) ||
      EFI_ERROR (Io->ReadDisk (Io, 1, 510, 3, Bytes)) ||
      Bytes[0] != 0x55 || Bytes[1] != 0xaa || Bytes[2] != 0xf8 ||
      EFI_ERROR (gBS->HandleProtocol (Disk, &gEfiSimpleFileSystemProtocolGuid, (VOID **)&Fs)) ||
      EFI_ERROR (Fs->OpenVolume (Fs, &Root))) {
    return FALSE;
  }
  Status = Root->Open (Root, &File, L"\\EFI\\UniXNU\\unixnu.toml", EFI_FILE_MODE_READ, 0);
  Root->Close (Root);
  if (EFI_ERROR (Status)) {
    return FALSE;
  }
  Status = File->Read (File, &Size, Bytes);
  File->Close (File);
  return !EFI_ERROR (Status) && Size >= 11 && Size < sizeof (Bytes) &&
         CompareMem (Bytes, "version = 1", 11) == 0;
}
