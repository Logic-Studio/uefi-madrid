#include <Library/HobLib.h>
#include <Library/PcdLib.h>
#include <ArtBoard.h>
#include "MadridData.h"

EFI_STATUS
EFIAPI
PlatformPeim (VOID)
{
  if ((mMadrid.GicD != FixedPcdGet64 (PcdGicDistributorBase)) ||
      (mMadrid.GicR != FixedPcdGet64 (PcdGicRedistributorsBase))) {
    return EFI_COMPROMISED_DATA;
  }

  BuildFvHob (FixedPcdGet64 (PcdFvBaseAddress), FixedPcdGet32 (PcdFvSize));
  if (BuildGuidDataHob (&gArtBoardInfoGuid, &mMadrid, sizeof (mMadrid)) == NULL) {
    return EFI_OUT_OF_RESOURCES;
  }
  return EFI_SUCCESS;
}
