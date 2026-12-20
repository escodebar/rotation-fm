# Smart Playlists

Back in 2013ish I used to have a setup to identify and filter Albums I liked.
Using iTunes' smart playlists feature I created a series of playlists which would list newly added albums, or the most played albums, discarded albums etc.
This repository aims to reproduce some of that functionality.

## Motivation

People often ask me: But why not spotify?

There are a couple of reasons:

Albums as unit of music
: Many artists put a lot of effort into creating an album. I want to consume the art by listening to it as it was meant. Listening to single songs does not feel as immersive as listening to whole albums. While you can tune these clients to play full albums, the recommendations work only on single songs.

A different way to experience music
: I believe that taste is seasonal. While you might enjoy something right now, it might get boring in a couple of weeks, but interesting again in a year. With streaming platforms it is really hard to get to this data and generate playlists based on that data. 

Ownership of music
: If for some reason one of my albums is not available on one of the streaming platforms, I will be missing something. With this set of smart playlists I can determine which music is really valuable to me and use it as a filter to later buy it on vinyl.

## Commands

```docopt
Smart Playlists.

Usage:
  smart-playlists update [<name>]

Options:
  -h --help     Show this screen.
  --version     Show version.

```

If a name is not provided, all smart playlists are created/updated.

## Definitions

- An album counts as played, if it was listened to from start to end.
- An album counts as skipped, if while playing it, I chose to play a different album
- Most played is based on full plays

## Available Playlists

To Discover
: contains all the albums added in the past month which were not played yet.

To Refurbish
: contains all the albums added in the past 3 months which were skipped at least once and up to 3 times.

To Delete
: contains all the albums which were skipped more than 3 times in the past month.

Flavor of the Month
: Contains the most played albums from the past month

Flavor of the Season
: Contains the most played albums from the past 3 months

Flavor of the Year
: Contains the most played albums from the past year

Top 10
: Contains the 10 most played albums

Top 50
: Contains the 50 most played albums

Top 250
: Contains the 250 most played albums
