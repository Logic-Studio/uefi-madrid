#include <Uefi.h>
#include <Protocol/GraphicsOutput.h>
#include <Library/BaseLib.h>
#include <Library/BaseMemoryLib.h>
#include <Library/FrameBufferBltLib.h>
#include <Library/HobLib.h>
#include <Library/MemoryAllocationLib.h>
#include <Library/PrintLib.h>
#include <Library/SerialPortLib.h>
#include <Library/UefiBootServicesTableLib.h>
#include <ArtBoard.h>
#include <EarlyLog.h>

typedef struct {
  EFI_GRAPHICS_OUTPUT_PROTOCOL          Gop;
  EFI_GRAPHICS_OUTPUT_MODE_INFORMATION Info;
  EFI_GRAPHICS_OUTPUT_PROTOCOL_MODE    Mode;
  FRAME_BUFFER_CONFIGURE               *BltConfig;
  EFI_HANDLE                           Handle;
  UINT32                               Crc;
} DISPLAY;

STATIC DISPLAY mDisplays[2];

STATIC VOID
Log (CHAR8 *Text)
{
  SerialPortWrite ((UINT8 *)Text, AsciiStrLen (Text));
}

STATIC EFI_STATUS EFIAPI
Query (EFI_GRAPHICS_OUTPUT_PROTOCOL *This, UINT32 Number, UINTN *Size,
       EFI_GRAPHICS_OUTPUT_MODE_INFORMATION **Info)
{
  if ((This == NULL) || (Size == NULL) || (Info == NULL) || (Number != 0)) {
    return EFI_INVALID_PARAMETER;
  }
  *Size = sizeof (*This->Mode->Info);
  *Info = AllocateCopyPool (*Size, This->Mode->Info);
  return (*Info == NULL) ? EFI_OUT_OF_RESOURCES : EFI_SUCCESS;
}

STATIC EFI_STATUS EFIAPI
Set (EFI_GRAPHICS_OUTPUT_PROTOCOL *This, UINT32 Number)
{
  if ((This == NULL) || (Number != 0)) {
    return EFI_UNSUPPORTED;
  }
  ZeroMem ((VOID *)(UINTN)This->Mode->FrameBufferBase, This->Mode->FrameBufferSize);
  return EFI_SUCCESS;
}

STATIC EFI_STATUS EFIAPI
Blt (EFI_GRAPHICS_OUTPUT_PROTOCOL *This, EFI_GRAPHICS_OUTPUT_BLT_PIXEL *Pixels,
     EFI_GRAPHICS_OUTPUT_BLT_OPERATION Op, UINTN Sx, UINTN Sy, UINTN Dx, UINTN Dy,
     UINTN Width, UINTN Height, UINTN Delta)
{
  if ((This == NULL) || ((Pixels == NULL) && (Op != EfiBltVideoToVideo))) {
    return EFI_INVALID_PARAMETER;
  }
  return FrameBufferBlt (((DISPLAY *)This)->BltConfig, Pixels, Op, Sx, Sy, Dx, Dy, Width, Height, Delta);
}

STATIC EFI_STATUS
InstallRamGop (DISPLAY *D, UINT32 Width, UINT32 Height, UINT32 Stride)
{
  VOID *Buffer;
  UINTN Size = 0;
  RETURN_STATUS Status;

  D->Info.HorizontalResolution = Width;
  D->Info.VerticalResolution   = Height;
  D->Info.PixelsPerScanLine    = Stride;
  D->Info.PixelFormat          = PixelBlueGreenRedReserved8BitPerColor;
  D->Mode.MaxMode = 1;
  D->Mode.Info = &D->Info;
  D->Mode.SizeOfInfo = sizeof (D->Info);
  D->Mode.FrameBufferSize = Stride * Height * 4;
  D->Gop = (EFI_GRAPHICS_OUTPUT_PROTOCOL){ Query, Set, Blt, &D->Mode };
  Buffer = AllocatePages (EFI_SIZE_TO_PAGES (D->Mode.FrameBufferSize));
  if (Buffer == NULL) {
    return EFI_OUT_OF_RESOURCES;
  }
  D->Mode.FrameBufferBase = (UINTN)Buffer;
  Status = FrameBufferBltConfigure (Buffer, &D->Info, NULL, &Size);
  if (Status != RETURN_BUFFER_TOO_SMALL) {
    return EFI_DEVICE_ERROR;
  }
  D->BltConfig = AllocatePool (Size);
  if (D->BltConfig == NULL) {
    return EFI_OUT_OF_RESOURCES;
  }
  Status = FrameBufferBltConfigure (Buffer, &D->Info, D->BltConfig, &Size);
  if (RETURN_ERROR (Status)) {
    return Status;
  }
  return gBS->InstallMultipleProtocolInterfaces (&D->Handle, &gEfiGraphicsOutputProtocolGuid,
                                                &D->Gop, NULL);
}

STATIC UINT32
Checksum (DISPLAY *D)
{
  return CalculateCrc32 ((VOID *)(UINTN)D->Mode.FrameBufferBase, D->Mode.FrameBufferSize);
}

// Render a logical rectangle clockwise on the rear panel. GOP coordinates
// themselves remain native, so consumers can still address the physical rows.
STATIC BOOLEAN
TestGop (DISPLAY *D, BOOLEAN Rotate)
{
  EFI_GRAPHICS_OUTPUT_PROTOCOL *Gop;
  EFI_GRAPHICS_OUTPUT_MODE_INFORMATION *Info;
  EFI_GRAPHICS_OUTPUT_BLT_PIXEL Sample;
  EFI_GRAPHICS_OUTPUT_BLT_PIXEL Bars[] = {
    { 0, 0, 255, 0 }, { 0, 255, 0, 0 }, { 255, 0, 0, 0 }, { 255, 255, 255, 0 }
  };
  UINTN Size;
  UINTN Width;
  UINTN Height;
  CHAR8 Line[96];

  if (EFI_ERROR (gBS->HandleProtocol (D->Handle, &gEfiGraphicsOutputProtocolGuid, (VOID **)&Gop)) ||
      (Gop != &D->Gop) || EFI_ERROR (Gop->SetMode (Gop, 0)) ||
      EFI_ERROR (Gop->QueryMode (Gop, 0, &Size, &Info))) {
    return FALSE;
  }
  Width = Rotate ? Info->VerticalResolution : Info->HorizontalResolution;
  Height = Rotate ? Info->HorizontalResolution : Info->VerticalResolution;
  FreePool (Info);
  SetMem ((VOID *)(UINTN)D->Mode.FrameBufferBase, D->Mode.FrameBufferSize, 0xA5);
  for (UINTN Idx = 0; Idx < ARRAY_SIZE (Bars); ++Idx) {
    UINTN W = Width / ARRAY_SIZE (Bars);
    UINTN X = W * Idx;
    UINTN Y = 0;
    UINTN H = Height;
    if (Rotate) {
      UINTN OldX = X;
      X = Height - Y - H;
      Y = OldX;
      H = W;
      W = Height;
    }
    if (EFI_ERROR (Gop->Blt (Gop, &Bars[Idx], EfiBltVideoFill, 0, 0, X, Y, W, H, 0)) ||
        EFI_ERROR (Gop->Blt (Gop, &Sample, EfiBltVideoToBltBuffer, X + W - 1, Y + H - 1,
                             0, 0, 1, 1, 0)) ||
        (CompareMem (&Sample, &Bars[Idx], 3) != 0)) {
      return FALSE;
    }
  }
  D->Crc = Checksum (D);
  AsciiSPrint (Line, sizeof (Line), "MADRID:GOP %ux%u stride=%u CRC32=%08x\n",
               D->Info.HorizontalResolution, D->Info.VerticalResolution,
               D->Info.PixelsPerScanLine, D->Crc);
  Log (Line);
  return TRUE;
}

STATIC CONST ART_BOARD_INFO *
GetBoard (VOID)
{
  VOID                 *Hob = GetFirstGuidHob (&gArtBoardInfoGuid);
  CONST ART_BOARD_INFO *Board;

  if ((Hob == NULL) || (GET_GUID_HOB_DATA_SIZE (Hob) != sizeof (*Board))) {
    return NULL;
  }
  Board = GET_GUID_HOB_DATA (Hob);
  Hob = GetFirstGuidHob (&gMadridEntryArgGuid);
  if ((Hob == NULL) || (GET_GUID_HOB_DATA_SIZE (Hob) != sizeof (UINT64)) ||
      (ReadUnaligned64 (GET_GUID_HOB_DATA (Hob)) != MADRID_LAB_DTB) ||
      (SwapBytes32 (ReadUnaligned32 ((UINT32 *)(UINTN)MADRID_LAB_DTB)) != 0xD00DFEED)) {
    return NULL;
  }
  if ((Board->Version != ART_BOARD_VERSION) || (Board->TimerHz != 19200000) ||
      (Board->GicD != 0x17000000) || (Board->GicR != 0x17080000) ||
      (Board->Width != 1208) || (Board->Height != 2624) ||
      (Board->RearWidth != 596) || (Board->RearHeight != 976) ||
      (Board->SocId != 707) || (Board->GpuId != 0x44051401) ||
      (Board->Stride != 1216) || (Board->RearStride != 640) || (Board->Unresolved != 13)) {
    return NULL;
  }
  for (UINTN Idx = 0; Idx < ARRAY_SIZE (Board->Mpidr); ++Idx) {
    UINT32 Expected = Idx < 3 ? 0x512f0031 : (Idx < 6 ? 0x511f0031 : 0x510f0031);
    if ((Board->Mpidr[Idx] != (Idx << 8)) || (Board->Midr[Idx] != Expected)) {
      return NULL;
    }
  }
  for (UINTN Idx = 0; Idx < ARRAY_SIZE (Board->Fixed); ++Idx) {
    CONST ART_EXCLUSION *Span = &Board->Fixed[Idx];
    if ((Span->Start >= Span->EndExclusive) ||
        ((Idx > 0) && (Span->Start < Board->Fixed[Idx - 1].EndExclusive))) {
      return NULL;
    }
  }
  for (UINTN Idx = 0; Idx < ARRAY_SIZE (Board->AndroidRam); ++Idx) {
    CONST ART_EXCLUSION *Bank = &Board->AndroidRam[Idx];
    if ((Bank->Start >= Bank->EndExclusive) || ((Bank->Start | Bank->EndExclusive) & 4095) ||
        ((Idx > 0) && (Bank->Start < Board->AndroidRam[Idx - 1].EndExclusive))) {
      return NULL;
    }
  }
  return Board;
}

// Three by five glyphs for 8975 and stage 04, in logical display coordinates.
STATIC BOOLEAN
DrawStatus (DISPLAY *D, BOOLEAN Rear)
{
  STATIC CONST UINT8 Glyphs[][5] = {
    {7,5,7,5,7}, {7,5,7,1,7}, {7,1,1,1,1}, {7,4,7,1,7},
    {0,0,0,0,0}, {7,5,5,5,7}, {5,5,7,1,1}
  };
  EFI_GRAPHICS_OUTPUT_BLT_PIXEL White = {255, 255, 255, 0};
  EFI_GRAPHICS_OUTPUT_PROTOCOL *G = &D->Gop;
  UINTN First = Rear ? 5 : 0;
  UINTN Scale = Rear ? 32 : 24;
  UINTN Width = Rear ? D->Info.VerticalResolution : D->Info.HorizontalResolution;
  UINTN Height = Rear ? D->Info.HorizontalResolution : D->Info.VerticalResolution;
  UINTN Left = (Width - ((ARRAY_SIZE (Glyphs) - First) * 4 - 1) * Scale) / 2;
  UINTN Top = (Height - 5 * Scale) / 2;
  CHAR8 Line[80];

  if (EFI_ERROR (G->SetMode (G, 0))) {
    return FALSE;
  }
  for (UINTN I = First; I < ARRAY_SIZE (Glyphs); ++I) {
    for (UINTN Row = 0; Row < 5; ++Row) {
      for (UINTN Col = 0; Col < 3; ++Col) {
        if ((Glyphs[I][Row] & (4 >> Col)) != 0) {
          UINTN X = Left + (4 * (I - First) + Col) * Scale;
          UINTN Y = Top + Row * Scale;
          if (EFI_ERROR (G->Blt (G, &White, EfiBltVideoFill, 0, 0,
                                 Rear ? Height - Y - Scale : X, Rear ? X : Y, Scale, Scale, 0))) {
            return FALSE;
          }
        }
      }
    }
  }
  D->Crc = Checksum (D);
  AsciiSPrint (Line, sizeof (Line), "MADRID:04 STATUS%u CRC32=%08x\n", (UINT32)Rear, D->Crc);
  Log (Line);
  return TRUE;
}

UINT32 VirtProbe (VOID);
UINT32 VirtBreakTest (VOID);

STATIC BOOLEAN
CheckPlatform (VOID)
{
  STATIC CONST CHAR8 Start[] = "MADRID:SEC\nMADRID:DXE\nMADRID:SM8975 HOB OK\n";
  MADRID_LOG Scratch = { 0 };
  CHAR8 Line[96];
  UINT32 Version;
  UINT32 Syndrome;
  UINT32 Dist;
  UINT32 Redist;

  if (EARLY_LOG->Cursor != sizeof (Start) - 1 ||
      CompareMem ((VOID *)EARLY_LOG->Bytes, Start, sizeof (Start) - 1) != 0) {
    Log ("MADRID:E01 LOG\n");
    return FALSE;
  }
  for (UINTN I = 0; I < 1031; ++I) {
    AppendByte (&Scratch, (UINT8)(I / 1024));
  }
  if ((Scratch.Cursor != 1031) || (Scratch.Bytes[6] != 1) || (Scratch.Bytes[7] != 0)) {
    return FALSE;
  }
  Log ("MADRID:01 SEC-DXE LOG OK\n");

  Dist = (*(volatile UINT32 *)(UINTN)0x0800FFE8 >> 4) & 15;
  Redist = (*(volatile UINT32 *)(UINTN)0x080AFFE8 >> 4) & 15;
  Version = VirtProbe ();
  AsciiSPrint (Line, sizeof (Line), "MADRID:02 GIC=%u/%u PSCI=%08x\n", Dist, Redist, Version);
  Log (Line);
  if (Dist != 3 || Redist != 3 || Version < 2 || Version >= 0x20000) {
    return FALSE;
  }
  Syndrome = VirtBreakTest ();
  AsciiSPrint (Line, sizeof (Line), "MADRID:03 BRK ESR=%08x\n", Syndrome);
  Log (Line);
  return Syndrome == 0xF2000020;
}

BOOLEAN CheckRamDisk (EFI_HANDLE *Disk, BOOLEAN *Xnu);
BOOLEAN CheckVolume (EFI_HANDLE Disk);
EFI_STATUS StartMenu (EFI_HANDLE Image, EFI_HANDLE Display, BOOLEAN Xnu);

EFI_STATUS EFIAPI
MadridEntry (EFI_HANDLE Image, EFI_SYSTEM_TABLE *Table)
{
  CONST ART_BOARD_INFO *Board;

  Log ("MADRID:DXE\n");
  Board = GetBoard ();
  if (Board == NULL) {
    Log ("MADRID:BAD HOB\n");
  } else {
    Log ("MADRID:SM8975 HOB OK\n");
    if (!CheckPlatform ()) {
      Log ("MADRID:E02 PLATFORM\n");
      CpuDeadLoop ();
      return EFI_DEVICE_ERROR;
    }
    DISPLAY *Main = &mDisplays[0];
    DISPLAY *Rear = &mDisplays[1];
    if (EFI_ERROR (InstallRamGop (Main, Board->Width, Board->Height, Board->Stride)) ||
        EFI_ERROR (InstallRamGop (Rear, Board->RearWidth, Board->RearHeight, Board->RearStride)) ||
        (Main->Handle == Rear->Handle) || !TestGop (Main, FALSE) || !TestGop (Rear, TRUE) ||
        (Checksum (Main) != Main->Crc)) {
      Log ("MADRID:BAD GOP\n");
    } else {
      Log ("MADRID:ISOLATED\n");
      if (DrawStatus (Main, FALSE) && DrawStatus (Rear, TRUE) && Checksum (Main) == Main->Crc) {
        EFI_HANDLE Disk;
        BOOLEAN Xnu;
        if (CheckRamDisk (&Disk, &Xnu)) {
          Log (Xnu ? "MADRID:05 UniXNURamDiskDxe 458752x512 READONLY OK\n" :
                     "MADRID:05 UniXNURamDiskDxe 2048x512 READONLY OK\n");
          if (!CheckVolume (Disk)) {
            Log ("MADRID:E06 VOLUME\n");
          } else {
            Log (Xnu ? "MADRID:06 DiskIo FAT32 unixnu.toml OK\n" :
                       "MADRID:06 DiskIo FAT12 unixnu.toml OK\n");
            CHAR8 Marker[64];
            AsciiSPrint (Marker, sizeof (Marker), "MADRID:FRAME %08x\n", (UINT32)Main->Mode.FrameBufferBase);
            Log (Marker);
            if (EFI_ERROR (StartMenu (Image, Main->Handle, Xnu)) || Checksum (Rear) != Rear->Crc) {
              Log ("MADRID:E07 MENU\n");
            } else {
              Log ("MADRID:07 MENU RETURN OK\nMADRID:HALT\n");
            }
          }
        } else {
          Log ("MADRID:E05 BLOCKIO\n");
        }
      } else {
        Log ("MADRID:E04 STATUS\n");
      }
    }
  }
  CpuDeadLoop ();
  return EFI_SUCCESS;
}
