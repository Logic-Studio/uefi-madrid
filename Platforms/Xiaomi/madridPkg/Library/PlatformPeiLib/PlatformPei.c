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
  // The lab loader supplies a bounded FDT slot instead of a phone entry register.
  UINT64 Dtb = MADRID_LAB_DTB;

  if ((CalculateCrc32 ((VOID *)(UINTN)Dtb, MADRID_FDT_SIZE) != MADRID_FDT_CRC) ||
      (mMadrid.GicD != FixedPcdGet64 (PcdGicDistributorBase)) ||
      (mMadrid.GicR != FixedPcdGet64 (PcdGicRedistributorsBase))) {
    STATIC UINT8 Error[] = "MADRID:E10 FDT\n";
    SerialPortWrite (Error, sizeof (Error) - 1);
    return EFI_COMPROMISED_DATA;
  }
  // FDT CRC above pins the chosen properties verified during the build.
  if (CalculateCrc32 ((VOID *)(UINTN)TEST_BASE, TEST_SIZE) != TEST_CRC) {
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
