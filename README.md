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

- [2026-12-19] Merge pull request #778 from df7cb/spotlist
  - Add unified multiplier window
  - Add Spot List window
  - Set contest band and mode category choices from contest
  - Merge pull request #777 from df7cb/hide_worked
- [2026-12-05] Allow selecting which spots to show in bandmap and cluster windows
- [2026-12-17] @mbridak Refine band information handling in contact_info. UDP contactinfo: <band> sen...
  - Merge pull request #776 from df7cb/housekeeping
- [2026-12-18] Relax tests to allow new UDC files
- [2026-12-17] Merge pull request #775 from df7cb/clusterspots
  - Make DX cluster spots clickable and theme their status
  - Centralize theme handling and spot colors in theme.py
- [2026-12-16] Show just one splash message (and faster startup)
  - Merge pull request #773 from mbridak/dont-reset-passband
  - @mbridak Fix set_mode command to use -1 Fixes #772
- [2026-12-15] Update RPM spec version to 26.12.15 and synchronize with pyproject.toml
  - @mbridak Add UDC file for 9A DX Contest with contest details and scoring rules
- [2026-12-14] Merge pull request #770 from df7cb/housekeeping
  - Align spots housekeeping with clock minutes
  - Shut down cleanly on SIGINT and SIGTERM
- [2026-12-13] @mbridak fix f-string formatting in MainWindow
  - Merge pull request #769 from df7cb/multis
- [2026-12-14] Add the TTC Tuesday's Telegraphy Contest plugin
  - Show the third multiplier mark in the log display
  - Fix the CQ WW RTTY multipliers and exchange boxes
- [2026-12-13] Re-initialise the contest when the station changes
  - Assign separate colors to double and triple mults
  - New action ADD_SPOT: add spot to local bandmap
  - Keep the dupe answer on ContactInfo
  - Score from the logged contact, and store points on spots
- [2026-12-12] Refresh bandmap dupe state when the period changes
  - Give DupeType 5 the contact context
  - Refresh stale spot flags on contest and log changes
  - Simplify spot aging
- [2026-12-11] Normalize modes, derive spot modes, and simplify Cabrillo
- [2026-12-12] @mbridak add extract_base_callsign function
- [2026-12-11] @mbridak Fix macro epanding incomment formatting in not1mm.spec
  - @mbridak Add build scripts for rpm packaes.
  - @mbridak Fix layout of Band checkbox items in configuration UI
- [2026-12-10] Merge pull request #766 from df7cb/spotslib
  - Restore the callsign SPACE refactor
  - Track marked spots in an IsMarked column
  - Merge origin/master into spotslib
  - Move the spots store into its own library
  - Merge pull request #736 from DJLax5/issue-721-grab-spot
- [2026-12-09] Merge pull request #765 from df7cb/macros
- [2026-12-10] Refactor macro editing
- [2026-12-08] Merge pull request #763 from df7cb/test-fixes
  - Add the missing FD-SRR and VHF-TOUR logs and fix their rules
  - Keep FM and NFM distinct when translating to TCI
  - Expect CQ WW's zone in NR as well
  - Update the 6cm and 3cm band tests to the canonical values
- [2026-12-07] Merge pull request #761 from df7cb/multis
  - @mbridak Fixes #762
  - Mark new multipliers in the bandmap
  - Apply the prefill data to the entry window and cover it with tests
  - Move the contest prefill hooks onto prefill_contact
- [2026-12-05] Gather the contact data into ContactInfo before the contest rules
- [2026-12-06] Spell IsMultiplier3 consistently with other fields
- [2026-12-03] @mbridak Fix ESM not working as expected Fixes #759 Refactor mousePressEvent assignmen...
- [2026-12-02] Merge pull request #760 from df7cb/debug
- [2026-11-23] Add Misc menu item for debug logging in selected modules
- [2026-12-01] Merge pull request #757 from mbridak/speed-up-checkwindow
  - @mbridak speed up  CheckWindow performance. optimize super_check for improved match extraction
  - Merge pull request #756 from mbridak/rv6fx-VHF-SHF-improvements
  - @mbridak changes from rv6fx, VHF/SHF improvements: Bandmap freeze fix on 6cm/3cm, dedi...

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
