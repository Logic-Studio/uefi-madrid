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

STATIC EFI_GRAPHICS_OUTPUT_MODE_INFORMATION mInfo;
STATIC EFI_GRAPHICS_OUTPUT_PROTOCOL_MODE    mMode;
STATIC FRAME_BUFFER_CONFIGURE               *mBlt;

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
  *Size = sizeof (mInfo);
  *Info = AllocateCopyPool (*Size, &mInfo);
  return (*Info == NULL) ? EFI_OUT_OF_RESOURCES : EFI_SUCCESS;
}

STATIC EFI_STATUS EFIAPI
Set (EFI_GRAPHICS_OUTPUT_PROTOCOL *This, UINT32 Number)
{
  if ((This == NULL) || (Number != 0)) {
    return EFI_UNSUPPORTED;
  }
  ZeroMem ((VOID *)(UINTN)mMode.FrameBufferBase, mMode.FrameBufferSize);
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
  return FrameBufferBlt (mBlt, Pixels, Op, Sx, Sy, Dx, Dy, Width, Height, Delta);
}

STATIC EFI_GRAPHICS_OUTPUT_PROTOCOL mGop = { Query, Set, Blt, &mMode };

STATIC EFI_STATUS
InstallRamGop (CONST ART_BOARD_INFO *Board)
{
  EFI_HANDLE    Handle = NULL;
  VOID          *Buffer;
  UINTN         Size = 0;
  RETURN_STATUS Status;

  // Only a volatile allocation. Neither panel is programmed.
  mInfo.HorizontalResolution = Board->Width;
  mInfo.VerticalResolution   = Board->Height;
  mInfo.PixelsPerScanLine    = Board->Width;
  mInfo.PixelFormat          = PixelBlueGreenRedReserved8BitPerColor;
  mMode.MaxMode              = 1;
  mMode.Info                 = &mInfo;
  mMode.SizeOfInfo           = sizeof (mInfo);
  mMode.FrameBufferSize      = Board->Width * Board->Height * sizeof (EFI_GRAPHICS_OUTPUT_BLT_PIXEL);
  Buffer = AllocatePages (EFI_SIZE_TO_PAGES (mMode.FrameBufferSize));
  if (Buffer == NULL) {
    return EFI_OUT_OF_RESOURCES;
  }
  mMode.FrameBufferBase = (UINTN)Buffer;
  Status = FrameBufferBltConfigure (Buffer, &mInfo, NULL, &Size);
  if (Status != RETURN_BUFFER_TOO_SMALL) {
    return EFI_DEVICE_ERROR;
  }
  mBlt = AllocatePool (Size);
  if (mBlt == NULL) {
    return EFI_OUT_OF_RESOURCES;
  }
  Status = FrameBufferBltConfigure (Buffer, &mInfo, mBlt, &Size);
  if (RETURN_ERROR (Status)) {
    return Status;
  }
  return gBS->InstallMultipleProtocolInterfaces (&Handle, &gEfiGraphicsOutputProtocolGuid,
                                                &mGop, NULL);
}

STATIC BOOLEAN
TestGop (VOID)
{
  EFI_GRAPHICS_OUTPUT_PROTOCOL         *Gop;
  EFI_GRAPHICS_OUTPUT_MODE_INFORMATION *Info;
  EFI_GRAPHICS_OUTPUT_BLT_PIXEL        Sample;
  EFI_GRAPHICS_OUTPUT_BLT_PIXEL        Bars[] = {
    { 0, 0, 255, 0 }, { 0, 255, 0, 0 }, { 255, 0, 0, 0 }, { 255, 255, 255, 0 }
  };
  UINTN Size;
  UINTN Width;
  UINTN Height;
  CHAR8 Line[96];

  if (EFI_ERROR (gBS->LocateProtocol (&gEfiGraphicsOutputProtocolGuid, NULL, (VOID **)&Gop)) ||
      (Gop != &mGop) || EFI_ERROR (Gop->SetMode (Gop, 0)) ||
      EFI_ERROR (Gop->QueryMode (Gop, 0, &Size, &Info))) {
    return FALSE;
  }
  Width  = Info->HorizontalResolution;
  Height = Info->VerticalResolution;
  FreePool (Info);
  for (UINTN Idx = 0; Idx < ARRAY_SIZE (Bars); ++Idx) {
    UINTN X = Idx * (Width / ARRAY_SIZE (Bars));
    UINTN W = Width / ARRAY_SIZE (Bars);
    if (EFI_ERROR (Gop->Blt (Gop, &Bars[Idx], EfiBltVideoFill, 0, 0, X, 0, W, Height, 0)) ||
        EFI_ERROR (Gop->Blt (Gop, &Sample, EfiBltVideoToBltBuffer, X + W - 1, Height - 1,
                             0, 0, 1, 1, 0)) ||
        (CompareMem (&Sample, &Bars[Idx], sizeof (Sample)) != 0)) {
      return FALSE;
    }
  }
  AsciiSPrint (Line, sizeof (Line), "MADRID:GOP %ux%u CRC32=%08x\n", (UINT32)Width, (UINT32)Height,
               CalculateCrc32 ((VOID *)(UINTN)mMode.FrameBufferBase, mMode.FrameBufferSize));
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
      (Board->Unresolved != 13)) {
    return NULL;
  }
  for (UINTN Idx = 0; Idx < ARRAY_SIZE (Board->Mpidr); ++Idx) {
    if (Board->Mpidr[Idx] != (Idx << 8)) {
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
  return Board;
}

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
    if (EFI_ERROR (InstallRamGop (Board)) || !TestGop ()) {
      Log ("MADRID:BAD GOP\n");
    } else {
      Log ("MADRID:HALT\n");
    }
  }
  CpuDeadLoop ();
  return EFI_SUCCESS;
}
