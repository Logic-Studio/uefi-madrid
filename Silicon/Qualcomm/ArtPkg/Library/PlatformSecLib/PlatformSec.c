#include <Base.h>
#include <Library/SerialPortLib.h>

VOID
PlatformInitialize (VOID)
{
  STATIC UINT8 Message[] = "MADRID:SEC\n";
  SerialPortWrite (Message, sizeof (Message) - 1);
}
