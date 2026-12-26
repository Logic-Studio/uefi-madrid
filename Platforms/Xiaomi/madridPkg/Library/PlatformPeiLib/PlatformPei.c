#include <Library/HobLib.h>
#include <Library/PcdLib.h>
#include <Library/BaseLib.h>
#include <ArtBoard.h>
#include <Library/SerialPortLib.h>
#include "MadridData.h"

EFI_STATUS
EFIAPI
PlatformPeim (VOID)
{
  // The simulation accepts exactly one slot before touching loader data.
  UINT64 Dtb = *(volatile UINT64 *)(UINTN)0x41400FF0;
  if (Dtb != MADRID_LAB_DTB) {
    STATIC UINT8 Error[] = "MADRID:E09 X0\n";
    SerialPortWrite (Error, sizeof (Error) - 1);
    return EFI_COMPROMISED_DATA;
  }

  UINT32 DtbCrc = CalculateCrc32 ((VOID *)(UINTN)Dtb, MADRID_FDT_SIZE);
  if (((DtbCrc != MADRID_FDT_CRC) && (DtbCrc != MADRID_XNU_FDT_CRC)) ||
      (0x08000000 != FixedPcdGet64 (PcdGicDistributorBase)) ||
      (0x080a0000 != FixedPcdGet64 (PcdGicRedistributorsBase))) {
    STATIC UINT8 Error[] = "MADRID:E10 FDT\n";
    SerialPortWrite (Error, sizeof (Error) - 1);
    return EFI_COMPROMISED_DATA;
  }
  // The packed test leaves /chosen empty so fallback cannot mask a broken mailbox.
  CONST UINT64 *Mailbox = (CONST UINT64 *)(UINTN)MAILBOX_BASE;
  if (DtbCrc == MADRID_XNU_FDT_CRC) {
    // TEST_BASE holds only the host's transport length and CRC in this mode.
    // Neither the firmware nor the guest accepts an address from that record.
    CONST UINT32 *Record = (CONST UINT32 *)(UINTN)TEST_BASE;
    if ((Mailbox[0] != 0) || (Record[0] != 0x554E584D) ||
        (Record[1] != XNU_SIZE) ||
        (Record[2] != CalculateCrc32 ((VOID *)(UINTN)XNU_BASE, XNU_SIZE))) {
      STATIC UINT8 Error[] = "MADRID:E12 XNU VOLUME\n";
      SerialPortWrite (Error, sizeof (Error) - 1);
      return EFI_COMPROMISED_DATA;
    }
  } else if (Mailbox[0] == 0x314B44524E584E55ULL) {
    if (Mailbox[1] != PACKED_BASE || Mailbox[2] < 32 || Mailbox[2] > TEST_SIZE) {
      return EFI_COMPROMISED_DATA;
    }
  } else if (CalculateCrc32 ((VOID *)(UINTN)TEST_BASE, TEST_SIZE) != TEST_CRC) {
    STATIC UINT8 Error[] = "MADRID:E11 INITRD\n";
    SerialPortWrite (Error, sizeof (Error) - 1);
    return EFI_COMPROMISED_DATA;
  }

  BuildFvHob (FixedPcdGet64 (PcdFvBaseAddress), FixedPcdGet32 (PcdFvSize));
  if ((BuildGuidDataHob (&gMadridEntryArgGuid, &Dtb, sizeof (Dtb)) == NULL) ||
      (BuildGuidDataHob (&gArtBoardInfoGuid, &mMadrid, sizeof (mMadrid)) == NULL)) {
    return EFI_OUT_OF_RESOURCES;
  }
  return EFI_SUCCESS;
}
