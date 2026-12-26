#include <Uefi.h>
#include <Library/PrintLib.h>
#include <Library/SerialPortLib.h>
#include <Protocol/DiskIo.h>
#include <Protocol/SimpleFileSystem.h>
#include <Protocol/BlockIo.h>
#include <Protocol/DevicePath.h>
#include <Library/BaseMemoryLib.h>
#include <Library/UefiBootServicesTableLib.h>

BOOLEAN CheckRamDisk (EFI_HANDLE *Disk, BOOLEAN *Xnu);
STATIC UINT8 mLastSector[512];
STATIC EFI_LBA mLastBlock;

// Expect exactly one producer in the virtual machine.
BOOLEAN
CheckRamDisk (EFI_HANDLE *Disk, BOOLEAN *Xnu)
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
      Media->BlockSize != 512 || Media->IoAlign != 1 ||
      (Media->LastBlock != 2047 && Media->LastBlock != 458751)) {
    return FALSE;
  }
  UINT32 Id = Media->MediaId;
  if (Io->ReadBlocks (Io, Id, 0, sizeof (Data), Data) != EFI_SUCCESS) {
    return FALSE;
  }
  EFI_LBA Last = Media->LastBlock;
  *Xnu = Last == 458751;
  if (Data[510] != 0x55 || Data[511] != 0xaa || Data[11] != 0 || Data[12] != 2 || Data[21] != 0xf8 ||
      (*Xnu ? (CompareMem (Data + 82, "FAT32   ", 8) != 0 ||
               Data[17] != 0 || Data[18] != 0 || Data[19] != 0 || Data[20] != 0 ||
               Data[32] != 0 || Data[33] != 0 || Data[34] != 7 || Data[35] != 0)
            : CompareMem (Data + 54, "FAT12   ", 8) != 0)) {
    return FALSE;
  }
  *Disk = Handle;
  mLastBlock = Last;
  return Io->ReadBlocks (Io, Id + 1, 0, 512, Data) == EFI_MEDIA_CHANGED &&
         Io->ReadBlocks (Io, Id, 0, 511, Data) == EFI_BAD_BUFFER_SIZE &&
         Io->ReadBlocks (Io, Id, Last, 1024, Data) == EFI_INVALID_PARAMETER &&
         Io->ReadBlocks (Io, Id, Last + 1, 512, Data) == EFI_INVALID_PARAMETER &&
         Io->WriteBlocks (Io, Id, Last, 512, Data) == EFI_WRITE_PROTECTED &&
         Io->ReadBlocks (Io, Id, Last, 512, mLastSector) == EFI_SUCCESS &&
         (*Xnu || IsZeroBuffer (mLastSector, sizeof (mLastSector)));
}

STATIC BOOLEAN
Failed (CONST CHAR8 *Step, EFI_STATUS Status)
{
  if (EFI_ERROR (Status)) {
    CHAR8 Message[96];
    UINTN Count = AsciiSPrint (Message, sizeof (Message), "MADRID:STORAGE %a %r\n", Step, Status);
    SerialPortWrite ((UINT8 *)Message, Count);
    return TRUE;
  }
  return FALSE;
}

BOOLEAN CheckVolume (EFI_HANDLE Disk);

BOOLEAN
CheckVolume (EFI_HANDLE Disk)
{
  EFI_DISK_IO_PROTOCOL *Io;
  EFI_SIMPLE_FILE_SYSTEM_PROTOCOL *Fs;
  EFI_FILE_PROTOCOL *Root;
  EFI_FILE_PROTOCOL *File;
  UINT8 Bytes[2048];
  UINTN Size = sizeof (Bytes);
  EFI_STATUS Status;

  gBS->ConnectController (Disk, NULL, NULL, FALSE);
  if (Failed ("disk", gBS->HandleProtocol (Disk, &gEfiDiskIoProtocolGuid, (VOID **)&Io)) ||
      Failed ("read BPB", Io->ReadDisk (Io, 1, 0, 512, Bytes)) ||
      Bytes[510] != 0x55 || Bytes[511] != 0xaa || Bytes[15] || Bytes[14] == 0 ||
      Failed ("FAT media", Io->ReadDisk (Io, 1, (UINT64)Bytes[14] * 512 - 1, 2, Bytes)) ||
      Bytes[1] != 0xf8 ||
      Failed ("last sector", Io->ReadDisk (Io, 1, mLastBlock * 512, sizeof (mLastSector), Bytes)) ||
      CompareMem (Bytes, mLastSector, sizeof (mLastSector)) != 0 ||
      Failed ("filesystem", gBS->HandleProtocol (Disk, &gEfiSimpleFileSystemProtocolGuid, (VOID **)&Fs)) ||
      Failed ("root", Fs->OpenVolume (Fs, &Root))) {
    return FALSE;
  }
  Status = Root->Open (Root, &File, L"\\EFI\\UniXNU\\unixnu.toml", EFI_FILE_MODE_READ, 0);
  Root->Close (Root);
  if (Failed ("config", Status)) {
    return FALSE;
  }
  Status = File->Read (File, &Size, Bytes);
  File->Close (File);
  return !Failed ("read config", Status) && Size >= 11 && Size < sizeof (Bytes) &&
         CompareMem (Bytes, "version = 1", 11) == 0;
}
