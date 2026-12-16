#pragma once

// Time on the wire and time in the code.
//
// OTB-1 writes times exactly as OTF-1 does, so libotb1 keeps no timestamp
// code of its own: these are libotf1's, from telemetry-protocol (the
// deps/telemetry-protocol submodule), under OTB-1's names. One
// implementation means a fix to it reaches every Overby format at once.
//
// In code a time is a count of milliseconds since the Unix epoch, UTC. On
// the wire it is the ISO-8601 / RFC 3339 string OTB-1 specifies. Nothing
// here reads the machine's clock: a caller that needs "now" supplies it, so
// the same code gives the same answer wherever and whenever it runs.
//
// formatTimestamp(time)
//     "2025-02-18T14:05:22Z", or "2025-02-18T14:05:22.250Z" when there is a
//     sub-second part. Always UTC, always 'Z'.
//
// parseTimestamp(text, out)
//     Accepts the same form, plus a numeric offset ("+01:00") in place of
//     'Z', since RFC 3339 allows one and other producers may use it.
//     Fractions finer than a millisecond are truncated. Returns false for
//     anything else, including an instant whose UTC year is not 0000 to
//     9999, such as 9999-12-31T23:59:59-01:00, since formatTimestamp could
//     not write it back.

#include <otf1/time.hpp>

namespace otb1 {

using TimeMs = otf1::TimeMs;
using otf1::formatTimestamp;
using otf1::parseTimestamp;

}  // namespace otb1
