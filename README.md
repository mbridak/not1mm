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


- [2026-12-31] Christoph Berg: Add WW PMC contest UDC and sample log
  - Christoph Berg: Consolidate call history prefill and UI cues
  - Christoph Berg: Various UI fixes
- [2026-12-30] Christoph Berg: Merge pull request #785 from mbridak/vfo
- [2026-12-29] Christoph Berg: Extract the log entry into its own window and pass it to plugins explicitly
- [2026-12-28] Christoph Berg: Support multiple configured radios, rotators and clusters
- [2026-12-26] Christoph Berg: Add a VFO model and drive radio state from discovered VFOs
  - Michael Bridak: Merge pull request #782 from df7cb/stats
  - Christoph Berg: Run black formatter
  - Christoph Berg: Revamp the statistics window around per-band totals
  - Christoph Berg: Show qso and mult count and score in one place
- [2026-12-22] Michael Bridak: Merge pull request #781 from df7cb/save_contact
  - Christoph Berg: Wait for complete exchange codes in live multipliers
  - Christoph Berg: Unify live and saved contact scoring through ContactInfo
- [2026-12-20] Michael Bridak: Merge pull request #780 from df7cb/spotlist
  - Christoph Berg: Show message when spotted in the cluster
  - Christoph Berg: Add a message area to show notifications
  - Christoph Berg: LASTLETTER multiplier usability improvments
  - Christoph Berg: Refine log and multiplier table behavior
  - Christoph Berg: Clean up some old files
  - Michael Bridak: @mbridak update UDC parsing placing section File Note into SOAPBOX_HINT.
- [2026-12-19] Michael Bridak: Merge pull request #778 from df7cb/spotlist
  - Christoph Berg: Add unified multiplier window
  - Christoph Berg: Add Spot List window
  - Christoph Berg: Set contest band and mode category choices from contest
  - Michael Bridak: Merge pull request #777 from df7cb/hide_worked
- [2026-12-18] Christoph Berg: Relax tests to allow new UDC files
- [2026-12-17] Michael Bridak: @mbridak Refine band information handling in contact_info. UDP contact...
  - Michael Bridak: Merge pull request #776 from df7cb/housekeeping
  - Michael Bridak: Merge pull request #775 from df7cb/clusterspots
  - Christoph Berg: Make DX cluster spots clickable and theme their status
  - Christoph Berg: Centralize theme handling and spot colors in theme.py
- [2026-12-16] Christoph Berg: Show just one splash message (and faster startup)
  - Michael Bridak: Merge pull request #773 from mbridak/dont-reset-passband
  - Michael Bridak: @mbridak Fix set_mode command to use -1 Fixes #772
- [2026-12-15] Michael Bridak: Update RPM spec version to 26.12.15 and synchronize with pyproject.toml
  - Michael Bridak: @mbridak Add UDC file for 9A DX Contest with contest details and scoring rules
- [2026-12-14] Michael Bridak: Merge pull request #770 from df7cb/housekeeping
  - Christoph Berg: Align spots housekeeping with clock minutes
  - Christoph Berg: Shut down cleanly on SIGINT and SIGTERM
  - Christoph Berg: Add the TTC Tuesday's Telegraphy Contest plugin
  - Christoph Berg: Show the third multiplier mark in the log display
  - Christoph Berg: Fix the CQ WW RTTY multipliers and exchange boxes
- [2026-12-13] Michael Bridak: @mbridak fix f-string formatting in MainWindow
  - Michael Bridak: Merge pull request #769 from df7cb/multis
  - Christoph Berg: Re-initialise the contest when the station changes
  - Christoph Berg: Assign separate colors to double and triple mults
  - Christoph Berg: New action ADD_SPOT: add spot to local bandmap
  - Christoph Berg: Keep the dupe answer on ContactInfo
  - Christoph Berg: Score from the logged contact, and store points on spots
- [2026-12-12] Christoph Berg: Refresh bandmap dupe state when the period changes
  - Christoph Berg: Give DupeType 5 the contact context
  - Christoph Berg: Refresh stale spot flags on contest and log changes
  - Christoph Berg: Simplify spot aging
  - Michael Bridak: @mbridak add extract_base_callsign function
- [2026-12-11] Christoph Berg: Normalize modes, derive spot modes, and simplify Cabrillo
  - Michael Bridak: @mbridak Fix macro epanding incomment formatting in not1mm.spec
  - Michael Bridak: @mbridak Add build scripts for rpm packaes.
  - Michael Bridak: @mbridak Fix layout of Band checkbox items in configuration UI
- [2026-12-10] Michael Bridak: Merge pull request #766 from df7cb/spotslib
  - Christoph Berg: Restore the callsign SPACE refactor
  - Christoph Berg: Track marked spots in an IsMarked column
  - Christoph Berg: Merge origin/master into spotslib
  - Christoph Berg: Move the spots store into its own library
  - Michael Bridak: Merge pull request #736 from DJLax5/issue-721-grab-spot
  - Christoph Berg: Refactor macro editing
- [2026-12-09] Michael Bridak: Merge pull request #765 from df7cb/macros
- [2026-12-08] Michael Bridak: Merge pull request #763 from df7cb/test-fixes
  - Christoph Berg: Add the missing FD-SRR and VHF-TOUR logs and fix their rules
  - Christoph Berg: Keep FM and NFM distinct when translating to TCI
  - Christoph Berg: Expect CQ WW's zone in NR as well
  - Christoph Berg: Update the 6cm and 3cm band tests to the canonical values
- [2026-12-07] Michael Bridak: Merge branch 'master' into issue-721-grab-spot
  - Michael Bridak: Merge pull request #761 from df7cb/multis
  - Michael Bridak: @mbridak Fixes #762
  - Christoph Berg: Mark new multipliers in the bandmap
  - Christoph Berg: Apply the prefill data to the entry window and cover it with tests
  - Christoph Berg: Move the contest prefill hooks onto prefill_contact
- [2026-12-06] Christoph Berg: Spell IsMultiplier3 consistently with other fields
- [2026-12-05] Christoph Berg: Allow selecting which spots to show in bandmap and cluster windows
  - Christoph Berg: Gather the contact data into ContactInfo before the contest rules
- [2026-12-03] Michael Bridak: Merge branch 'master' of http://github.com/mbridak/not1mm
  - Michael Bridak: @mbridak Fix ESM not working as expected Fixes #759 Refactor mousePres...
- [2026-12-02] Michael Bridak: Merge pull request #760 from df7cb/debug
- [2026-12-01] Michael Bridak: Merge pull request #757 from mbridak/speed-up-checkwindow
  - Michael Bridak: @mbridak speed up  CheckWindow performance. optimize super_check for i...
  - Michael Bridak: Merge pull request #756 from mbridak/rv6fx-VHF-SHF-improvements
  - Michael Bridak: @mbridak changes from rv6fx, VHF/SHF improvements: Bandmap freeze fix ...

See [CHANGELOG.md](CHANGELOG.md) for prior changes.

## Installation Flatpak, UV or RPM

### Via Flatpak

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

- 70+ [supported contests](Working_Contests.md)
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
