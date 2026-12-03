<!-- markdownlint-disable MD001 MD033 MD041 -->
<center>

# Not1MM

 ![logo](https://github.com/mbridak/not1mm/raw/master/not1mm/data/k6gte.not1mm.svg)

</center>

 The worlds #1 unfinished contest logger <sup>*According to my daughter Corinna.<sup>

[![PyPI](https://img.shields.io/pypi/v/not1mm)](https://pypi.org/project/not1mm/)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)
[![Python: 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![Made With:PyQt6](https://img.shields.io/badge/Made%20with-PyQt6-blue)](https://pypi.org/project/PyQt6/)
[![Code Maturity:Snot Nosed](https://img.shields.io/badge/Code%20Maturity-Snot%20Nosed-red)](https://xkcd.com/1695/)
[![PyPI Downloads](https://static.pepy.tech/personalized-badge/not1mm?period=monthly&units=INTERNATIONAL_SYSTEM&left_color=GREY&right_color=GREEN&left_text=Monthly%20Downloads)](https://pepy.tech/projects/not1mm)
[![PyPI Downloads](https://static.pepy.tech/personalized-badge/not1mm?period=total&units=INTERNATIONAL_SYSTEM&left_color=GREY&right_color=GREEN&left_text=Total%20Downloads)](https://pepy.tech/projects/not1mm)

![main screen](https://github.com/mbridak/not1mm/raw/master/pic/main.png)

### The Elephant in the Room

Not1MM's interface is a blatant ripoff of N1MM. It is NOT N1MM and any problem
you have with this software should in no way reflect on their software.

### Not1MM is NOT ment for interoperability with N1MM+

I wake up, take my first sip of coffee and am greeted by a lovely heartfelt [message](TomsAMassiveTwat.md) from Tom Wagner.
So I feel something may need to be clarified. Not1MM is... NOT N1MM neither is it N1MM+ or even N1MMPlus.
They're not ment to work with each other. It does send N1MM packets, but that's for nodered scoreboards, not Tom's beloved program.

You shouldn't bother Tom or his Team. They be cranky...

### The What

Not1MM is, in my opinion, a usable amateur radio, or HAM, contest logger. It's
written in Python 3.11+, and uses Qt6 framework for the graphical interface
and SQLite for the database.

### Target Environment

The primary target for this application is Linux and MacOS. It may be able to run on other
platforms, BSD and Windows. But I don't have a way, or desire, to directly support them.

### The Why

**Currently this exists for my own personal amusement**. I've recently retired
after 35+ years working for 'The Phone Company', GTE -> Verizon -> Frontier.
And being a Gentleman of Leisure, needed something to do in my free time.
I'm a casual contester and could not find any contesting software for Linux that
I wanted to use. There is [Tucnak](http://tucnak.nagano.cz/) which is very robust
and mature. It just wasn't for me.

## Code Maturity & Current Multi Multi Development Focus

Not1MM is, at times, fairly stable. Recently, it would seem that I'm desperately trying to change that. The current focus of development is adding support for [Multi Multi](Multi-Multi.md) contest operations. It is something that I have no practical experience in. So you can expect the same quality of code fit and finish.

## Our Code Contributors ✨

I wish to thank those who've contributed to the project. Below is an automatically
generated, 'cause I'm lazy, list of those who've submitted PR's.

<a href="https://github.com/mbridak/not1mm/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=mbridak/not1mm" alt="Avatar icons for code contributors." />
</a>

## Recent Changes

- [2026-12-03] @mbridak Fix ESM not working as expected Fixes #759 Refactor mousePressEvent assignmen...
- [2026-12-02] Merge pull request #760 from df7cb/debug
- [2026-11-23] Add Misc menu item for debug logging in selected modules
- [2026-12-01] Merge pull request #757 from mbridak/speed-up-checkwindow
  - @mbridak speed up  CheckWindow performance. optimize super_check for improved match extraction
  - Merge pull request #756 from mbridak/rv6fx-VHF-SHF-improvements
  - @mbridak changes from rv6fx, VHF/SHF improvements: Bandmap freeze fix on 6cm/3cm, dedi...
- [2026-11-28] @mbridak Fixed bandmap not expiring old spots.
- [2026-11-27] @mbridak Fix spot management in BandMapWindow for improved performance. Fixes 100% CPU...
- [2026-11-25] Merge pull request #750 from microphonon/CQWW
  - fix logging bug
  - @mbridak Update send_score method to use dynamicresults instead of scoreinfo
  - @mbridak Enable broadcast for radio_socket in N1MM class
  - @mbridak Fix crash on close with cluster window.
- [2026-11-23] Merge pull request #749 from df7cb/udc
  - Label every entry box when FrameText leaves a label out
  - Use the declared entry boxes in the report and exchange actions
  - @mbridak Update UDC file support for MacOS in user manual
  - Merge pull request #748 from df7cb/udc-multis
  - Check for a loaded contest before reading macros
  - Drop KHz suffix from Freq column header
  - Move OK1WC Memorial from a plugin to a shipped UDC
- [2026-11-22] Accept both UDC band spellings in one reader
  - Identify a contest by its definition's basename
  - Score the UDC multiplier rules
  - Build the Cabrillo QSO line from a CabrilloString
- [2026-11-21] Read .sec section lists by explicit file name
  - Score contests from a PointsRules declaration
- [2026-11-20] Load contests from UDC files, and ship the Silent Key Memorial
  - Read and validate UDC files, and build a contest from one
  - Document the class-based plugin and the named entry window
- [2026-11-19] Fill the declared columns and validate the multiplier mapping
  - Add optional per-box key-binding contexts
  - Remove the legacy entry-window layer and make SPACE per-box
  - Migrate the last entry-window shapes to named fields
  - Migrate the two-box entry-window contests to named fields
  - Migrate the three-box contests and derive the lookup/ESM fields
- [2026-11-18] Drive ESM from UDC's QsoErrorString
  - Migrate the special all-four contests to named fields
  - Migrate the standard entry-window contests to named fields
  - Migrate the pilot contests to named entry fields
  - Build the entry window from the contest's fields
- [2026-11-17] Refactor space and tab handling
- [2026-11-19] @mbridak Fix: Prevents undocked windows from clearing their display flags when the mai...
  - @mbridak Fix: Segfault on quit when TCI is enabled (VFO window's TCI client is never c...
  - @mbridak Fix: Ensure check window database is accessible before updating current contest. Fixes #747
  - @mbridak spider cluster command to show WWV information
  - @mbridak improve parse DX data and update cluster type handling. Fix DX-Spider Cluster...
- [2026-11-17] @mbridak Fix: Include soapbox lines in Cabrillo. fixes Cabrillo and filled soapbox lin...
- [2026-11-14] Merge pull request #745 from df7cb/contest-discovery
  - Build the contest picker from discovered contests
- [2026-11-13] Merge pull request #743 from df7cb/contest-refactor
  - Run black on all files touched
  - Drop the adapter for unconverted contest modules
  - Convert the general-logging modes to the contest base class
  - Convert the UKEI, WIA Remembrance and Winter Field Day contests to the contest base class
  - Convert the Trans-Tasman contest to the contest base class
  - Convert the grid-exchange contests to the contest base class
  - Convert the RSGB contests to the contest base class
- [2026-11-12] Convert the weekly tests to the contest base class
  - Convert the John Moyle Field Day contest to the contest base class
  - Convert the VHF/UHF contests to the contest base class
  - Convert the REF pair to the contest base class
  - SSA MT: convert the Manadstest pair to classes
  - SAC: convert the Scandinavian Activity Contest pair to classes
  - JIDX: convert the CW and phone contests to classes
  - IARU: convert the Region 1 Field Day pair and IARU HF to classes
  - RDXC: convert the Russian DX Contest to a class
  - RDA: convert the Russian District Award contest to a class
  - RAEM: convert the Ernst Krenkel Memorial contest to a class
  - PACC: convert the Dutch PACC contest to a class
  - NA Sprint: convert the Sprint pair to classes
  - NAQP: convert the three North American QSO Party contests to classes
  - Oceania: convert the two Oceania DX contests to classes
  - EU: convert six assorted European contests to classes
  - ES: convert the four Estonian contests to classes
  - EA: convert the three URE contests to classes
  - DARC: convert the three plugins to classes
  - CWops sprints: convert the five plugins to classes
  - CQ WW VHF: convert the plugin to a class
  - CQ WW: convert the CW, SSB and RTTY plugins to classes
  - CQ 160: convert the two plugins to classes
  - RAC Canada Day: convert the plugin to a class
  - QSO parties: convert the three plugins to classes
  - ARRL Field Day: convert the plugin to a class
  - ARRL single-band: convert the three plugins to classes
  - ARRL VHF: convert the three plugins to classes
  - ARRL SS: convert the two plugins to classes
  - ARRL DX: convert the two plugins to classes
  - contest: write the Cabrillo name as the ADIF CONTEST_ID
- [2026-11-11] contest: make the entry window's TAB order and space handling declarative
  - ARI: convert the 40/80 and DX plugins to classes
  - AGCW QRP: convert the plugin to a class
  - AADX: convert the two All Asia DX plugins to classes
  - 10-10: convert the four sprints to classes
  - contest: declare the sent exchange and expand it through process_macro
  - contest: answer questions about a call (contact_info)
  - contest: declare the multipliers and answer the dupe/mult questions
  - tests: pin versions after the plugin module is imported
- [2026-11-10] contest: identify a contest by its Cabrillo name
  - contest: use the Cabrillo names the sponsors actually expect
- [2026-11-09] contest plugins: share a ContestBase class and convert CQ WPX
  - Merge pull request #740 from microphonon/ss_bandmap
  - Merge pull request #723 from DJLax5/issue-445-export-dialog
  - fix main
  - Merge branch 'master' into issue-445-export-dialog
  - bandmap for SS
  - Delete .github/workflows/python-package.yml
  - @mbridak Fix: Add support for DARC VHF exchange format in ADIF generation
  - @mbridak disable socket draining in rigctld_command Fixes #738
- [2026-11-08] Fixed contests: Now accepts the filename in export
  - Add: Ask for the log export file name with a save dialog (#445)
- [2026-11-06] Merge pull request #735 from DJLax5/fix-voice-samplerate
  - Add audio resampling and play-back at the native sampling rate of the desired output sound devices
- [2026-11-05] Merge pull request #732 from DJLax5/issue-717-band-memory
  - Removed Preference.save in the update band memory
- [2026-11-04] Merge branch 'master' of http://github.com/mbridak/not1mm
  - Merge pull request #725 from DJLax5/issue-719-cq-freq
  - Merge pull request #728 from DJLax5/issue-717-band-memory
  - Merge pull request #727 from DJLax5/issue-722-utc-clock
- [2026-11-01] Band buttons: remember last frequency per band, mode and VFO (#717)
  - Store CQ frequency on F1 Key and Click, adds  switch to S&P on QSY option
- [2026-11-04] Adds a UTC clock to the top right of the main window
- [2026-11-03] Merge pull request #726 from DJLax5/issue-718-spot-dx
  - Merge pull request #731 from df7cb/new-spots-clear-freq
  - Make "new spots clear frequency" configurable
  - Merge pull request #730 from df7cb/contest
  - tci: the CW test expects the wrong command for sending text
  - Cabrillo name of EUHFC is EUHFC
  - tests: add the contest log corpus, its generator and its runner
  - US contests: in-area scoring and the empty section
  - VHF and distance contests: the band and mode multipliers
  - Award, DX and activity contests: the DXCC models and the prefixes
  - European HF contests: the stored exchange, the geographic points and the prefill
  - SAC: match the entities cty.dat actually stores
  - AADX contests: work out the duplicate before re-scoring, and guard the lookups
  - 10-10 contests: read the logged exchange, not the entry field
  - REF contests: the multiplier model and the stragglers
  - ARI contests: scoring, prefixes and the 40-80 Cabrillo name
  - JIDX contests: score only JA-DX contacts, and the Cabrillo category
  - NAQP and the CW activity tests
  - URE (Spain) contests: the exchange, EF0F and the multipliers
  - SSA Manadstest: the multiplier key and a locator crash
  - DARC contests: the DOK and prefix multipliers, and re-scoring duplicates
  - ERAU (Estonia) contests: the ES-only rule and the dupe windows
  - RSGB and UK contests: credit, modes and the multiplier model
  - WIA and VK contests: the dupe windows, the prefixes and the Oceania points
  - IARU contests: multipliers once per band, and the entrant's own zone
  - ARRL contests: contest credit, multipliers and the mode/band tables
  - CQ contests: fix the country, QTH and band multipliers
  - plugin_common: round-trip the station callsign through ADIF
  - ham_utility: add band_mhz_of() to normalise a stored band
  - database: make the period duplicate window half-open
  - plugin_common: read a contact's own time for a windowed dupe rule
  - plugin_common: share the ADIF import and the Cabrillo/EDI export
- [2026-11-01] Merge pull request #724 from DJLax5/issue-715-cabrillo-crash
  - Removed my call to a generic one
  - Merge pull request #711 from rxcomm/na-sprint
  - Fix Cabrillo export crash on QSO without exchange (#715)
  - Make SPOT_DX key action use MainWindow.spot_dx (#718)


See [CHANGELOG.md](CHANGELOG.md) for prior changes.

## Installation Flatpak or UV

### Via Flatpak

I'm pretty sure the flatpak works now. Let me know if it doesn't.

Go to the latest [Release](https://github.com/mbridak/not1mm/releases/latest) and grab the flatpak file.

#### Install

```bash
flatpak install --user not1mm.flatpak
```
#### Run it

```bash
flatpak run io.github.mbridak.not1mm 
```

Or find it in your launcher.

### Via uv installer

#### Prerequisites

Not1MM requires:

- PyQt6
- libportaudio2
- libxcb-cursor0 (maybe... Depends on the distro)

#### One liner install
  
```bash
curl -LsSf uvx.sh/not1mm/install.sh | sh
```

For more in depth info, please see the [installation](INSTALL.md) section.

## Documentation

I've nuked 90% of the README.md and moved it to a LaTeX file. So now you can get the [user manual](https://github.com/mbridak/not1mm/releases/latest) as a PDF file. I know some WILL NOT LIKE THIS. Sorry, not sorry.

## Features

A quick feature list, See the user manual for more details.

- 60+ [supported contests](Working_Contests.md)
- Lookup, QRZ and HamQTH
- CAT Control via rigctld, flrig or TCI
- CW Keyer Interface, [SwiftKeyer](https://github.com/mbridak/SwiftKeyer) for MacOS, [pywinkeyer](https://github.com/mbridak/PyWinKeyerSerial) or cwdaemon for Linux 
- Cluster and Bandmap
- Rotator control via rotctld
- [Multi Multi](Multi-Multi.md) (Kinda sketchy, but give it a try)
- N1MM Packet output for nodered
- WSJT-X FT8/FT4/ETC and RTTY via FLDIGI
- ADIF and Cabrillo output.
- And *Other Stuff*

## Known Issues

- Hamlib before 4.6.3 had a problem with sending CW and changing/reading the keying speed.
- wfview ~~before version 2.2~~ has issues with frequency reporting and CW sending.
