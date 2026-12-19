# UDC-FIELDS — User Defined Contest field reference

A `.udc` file is an INI-style text file in three sections — `[Author]`, `[File]`, `[Contest]`.  not1mm reads it with `not1mm/lib/parse_udc.py`; this document lists the parameters, marks which are **applied** (affect logging/scoring) and which are parsed but not applied, and spells out the enumerated values.  Keys are case-insensitive and comment lines start with `;` or `#`.

## Sections and fields

### `[Author]`
| Key | Status | Type | Notes |
|---|---|---|---|
| `AuthorName` | metadata | text |  |
| `Callsign` | metadata | text |  |
| `Email` | metadata | text |  |

### `[File]`
| Key | Status | Type | Notes |
|---|---|---|---|
| `Revision` | metadata | text |  |
| `LastUpdate` | metadata | text |  |
| `Description` | metadata | text |  |
| `Note` | metadata | text |  |

### `[Contest]`
| Key | Status | Type | Notes |
|---|---|---|---|
| `EntryWindowInfo` | applied | box list | The entry boxes and widths, e.g. `SNTText, 450, RCVText, 450`. |
| `LogInfo` | applied | column list | The log-window columns and widths. |
| `Multiplier1Name` | applied | text | Multiplier 1 display name. |
| `MultSqlString` | applied | multiplier key | Multiplier 1 kind (see below). |
| `IsMult1Per` | applied | `IsMultPer` | How multiplier 1 is counted. |
| `Multiplier2Name` | applied | text | Multiplier 2 display name. |
| `MultSqlString2` | applied | multiplier key | Multiplier 2 kind (see below). |
| `IsMult2Per` | applied | `IsMultPer` | How multiplier 2 is counted. |
| `Multiplier3Name` | applied | text | Multiplier 3 display name. |
| `MultSqlString3` | applied | multiplier key | Multiplier 3 kind (see below). |
| `IsMult3Per` | applied | `IsMultPer` | How multiplier 3 is counted. |
| `MultMult` | applied | `0`/`1` | Multiplier 1 counted in the score. |
| `DoNotCountMeAsMult` | applied | `True`/`False` | Don't count me as multiplier 1. |
| `CountMultOnlyFor` | applied | prefixes/continents | Count multiplier 1 only for these. |
| `DoNotCountMultOnlyFor` | applied | prefixes/continents | Do not count multiplier 1 for these. |
| `CountMultOnlyForSec` | applied | sections | Count multiplier 1 only for these sections. |
| `MultMult2` | applied | `0`/`1` | Multiplier 2 counted in the score. |
| `DoNotCountMeAsMult2` | applied | `True`/`False` | Don't count me as multiplier 2. |
| `CountMultOnlyFor2` | applied | prefixes/continents | Count multiplier 2 only for these. |
| `DoNotCountMultOnlyFor2` | applied | prefixes/continents | Do not count multiplier 2 for these. |
| `CountMultOnlyForSec2` | applied | sections | Count multiplier 2 only for these sections. |
| `MultMult3` | applied | `0`/`1` | Multiplier 3 counted in the score. |
| `DoNotCountMeAsMult3` | applied | `True`/`False` | Don't count me as multiplier 3. |
| `CountMultOnlyFor3` | applied | prefixes/continents | Count multiplier 3 only for these. |
| `DoNotCountMultOnlyFor3` | applied | prefixes/continents | Do not count multiplier 3 for these. |
| `CountMultOnlyForSec3` | applied | sections | Count multiplier 3 only for these sections. |
| `Name` | applied | text | N1MM's short name, e.g. MWC. Required; not unique. |
| `DisplayName` | applied | text | Shown in the contest picker and window title. |
| `CabrilloName` | applied | text | The CONTEST: value in a Cabrillo log, e.g. MWC. |
| `Mode` | applied | `CW`, `SSB`, `BOTH`, `RTTY` | Mode |
| `DupeType` | applied | `1`, `2`, `3`, `4` | Dupe rule |
| `ZoneType` | applied | `CQ`, `IARU` | Which zone the contest exchanges: CQ or ITU (IARU). |
| `Bands` | applied | band list | Bands |
| `SendsRTCScore` | applied | `True`/`False` | Send real-time score |
| `FrameText` | applied | text | One label per entry box, separated by spaces. |
| `DefaultContestExchange` | applied | text | A serial is "#"; otherwise the fixed text sent. |
| `ExchangeHint` | applied | text | Placeholder hint in the contest-setup dialog (not1mm extension). |
| `QsoErrorString` | applied | multi-line text | e.g. RcvNrText_Any_not_Empty, Exchange1Text_Any_not_Empty |
| `PointsPerContact` | applied | text | A number, or rules like "40m, 1, 80m, 2" or "SameContinent, 2, OtherContinent, 3". |
| `NumMults` | applied | `0`, `1`, `2`, `3` | Number of multipliers |
| `MultWindowType` | applied | text | The .sec file a section multiplier is checked against. |
| `CabrilloFormat` | applied | `0`, `1`, `2`, `3`, `4`, `5`, `99` | 1 is the standard QSO line; 99 uses CabrilloString. |
| `CabrilloVersion` | applied | `3`, `3.0` | Cabrillo version |
| `CabrilloString` | applied | text | The QSO line layout, used when CabrilloFormat is 99. |

#### Parsed, not applied
The following N1MM parameters are read and preserved, but do not affect not1mm yet:

`BandChangesPerPeriod`, `BonusPoints`, `BonusPoints2`, `CQZoneMultContest`, `CountBandChangesPerContest`, `CountBandChangesPerPeriod`, `CountBandOrModeChange`, `DigitalModeSqlString`, `DupeQSOMinutesAgo`, `DupeSqlString`, `EndOfContest`, `GenericPrintString`, `GenericPrintStringHeader`, `IsWorkable`, `MOBandChangeCountMax`, `MOBandChangeTimerDuration`, `MinimumOffTime`, `MultiOpCountableBandChange`, `MultipleSessions`, `OverlayCategory`, `Period`, `PointsMultAtTimeGMT`, `PointsMultAtTimeLocal`, `PointsMultByBand`, `PointsMultByCategory`, `PointsMultByContinent`, `PointsMultByCountry`, `PointsMultByMode`, `PowerMult`, `QsoNumbersByBand`, `ResetMultsEverySession`, `ResetSNEverySession`, `SOBandChangeCountMax`, `SOBandChangeTimerDuration`, `ScoreSummaryMultNames`, `SelfSpotAllowed`, `SetSentTimeForContact`, `ShowMyCountryStations`, `ShowWarcBands`, `SingleOpCountableBandChange`, `SpecialInstructions`, `StartOfContest`, `UsesLASTEXCHmacro`, `UsesWAECountries`, `WebAddress`

## Enumerated values
| Field | Values |
|---|---|
| Mode | CW, SSB, BOTH, RTTY |
| DupeType | `1` once in the contest ; `2` once per band ; `3` once per band and mode ; `4` no dupe checking |
| ZoneType | CQ, IARU |
| NumMults | 0, 1, 2, 3 |
| IsMultPer | `0` no multipliers ; `1` once per band ; `2` once per mode ; `3` once per band and mode ; `4` once only |
| CabrilloFormat | 0-5, 99 (1 = standard QSO line; 99 = CabrilloString) |
| CabrilloVersion | 3, 3.0 |
| MultiplierBands | `1` HF contest bands (160-10m) ; `2` HF + WARC ; `3` HF + VHF (6m, 2m) ; `4` VHF and up |
| MultMult | `1` counted in the score ; `0` visible but not counted |

## Entry window boxes (`EntryWindowInfo`)
`SNTText`, `RCVText`, `SntNrText`, `RcvNrText`, `Exchange1Text`, `MiscText`, `SectText`, `GridSquareText`, `NameText`, `CommentText`

## Log columns (`LogInfo`)
`SentReport`, `SentNr`, `ReceiveReport`, `NR`, `IsMultiplier1`, `IsMultiplier2`, `IsMultiplier3`, `CountryPrefix`, `Exchange1`, `Points`, `OpName`, `Comment`, `SectionText`, `Mode`, `Call`, `Freq`

## Multiplier keys (`MultSqlString`)
`CountryPrefix`, `WPXPrefix`, `Section`, `Sect`, `Grid`, `GridSquare`, `SGrid`, `FIELD`, `CallSign`, `LASTLETTER`, `Misc`, `Comment`, `Exchange`, `NR`, `CQZONE`, `IARUZONE`, `2LPREFIX`

