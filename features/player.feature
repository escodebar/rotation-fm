Feature: The player in Telegram
  One message with the album's cover that says what's playing, follows the
  music, and opens the library to choose what plays next.

  Background:
    Given the library holds "Love Letters", "The English Riviera" and "Summer 08" by Metronomy
    And the Telegram bot runs for me and my friend

  Scenario: The player says what's playing and what comes next
    Given I queue "Love Letters"
    And I queue "Summer 08"
    When I open the player
    Then the player says "▶ Metronomy - Love Letters\nNext: Metronomy - Summer 08"

  Scenario: The player follows the music
    When I open the player
    Then the player says "⏹ Nothing is playing"
    When I queue "Love Letters"
    Then the player says "▶ Metronomy - Love Letters"
    When I let it play to the end
    Then the player says "⏹ Nothing is playing"

  Scenario: Playing an album right away
    When I open the player
    And I queue "Love Letters"
    And I queue "Summer 08"
    Then the player says "▶ Metronomy - Love Letters\nNext: Metronomy - Summer 08"
    When I press "📚 Library"
    And I press "💿 Albums"
    And I press "Metronomy"
    And I press "The English Riviera"
    And I press "▶ Play now"
    Then track 1 of "The English Riviera" is playing
    And the player says "Playing Metronomy - The English Riviera\n\n▶ Metronomy - The English Riviera\nNext: Metronomy - Summer 08"

  @monthly
  Scenario: Playing an album next
    When I open the player
    And I queue "Love Letters"
    Then the player says "▶ Metronomy - Love Letters"
    When I press "📚 Library"
    And I press "💿 Albums"
    And I press "Metronomy"
    And I press "Summer 08"
    And I press "⏭ Play next"
    Then "Love Letters" is playing
    And the queue holds "Love Letters", then "Summer 08"

  Scenario: The albums most played first, each with its numbers
    Given I heard "Summer 08" from start to end 2 times, 10 days ago
    And I heard "Love Letters" from start to end 1 time, 3 days ago
    When I open the library
    And I press "💿 Albums"
    And I press "🔥 Most played"
    Then the player lists "Metronomy - Summer 08 · 2▶", then "Metronomy - Love Letters · 1▶"
    When I press "Metronomy - Summer 08 · 2▶"
    Then the player says "Metronomy - Summer 08\nPlayed twice; last played 10 days ago."
    When I press "◀ Back"
    Then the player says "🔥 Most played"

  Scenario: The albums most skipped first, also ones played a lot
    Given I skipped "Summer 08" 2 times, 5 days ago
    And I skipped "Love Letters" 1 time, 4 days ago
    When I open the library
    And I press "💿 Albums"
    And I press "⏭ Most skipped"
    Then the player lists "Metronomy - Summer 08 · 2⏭", then "Metronomy - Love Letters · 2▶ 1⏭"

  Scenario: A playlist shows its albums before it plays
    Given I heard "Love Letters" from start to end 2 times, 10 days ago
    And I heard "Summer 08" from start to end 1 time, 10 days ago
    When I open the player
    And I press "📚 Library"
    And I press "📋 Playlists"
    And I press "Top 10"
    Then the player says "Top 10: 2 album(s)\n1. Metronomy - Love Letters\n2. Metronomy - Summer 08"
    When I press "▶ Play"
    Then "Love Letters" is playing
    And the queue holds "Love Letters", then "Summer 08"

  Scenario: Skipping from the player
    When I open the player
    And I queue "Love Letters"
    And I queue "Summer 08"
    Then the player says "▶ Metronomy - Love Letters\nNext: Metronomy - Summer 08"
    When I press "⏭ Skip"
    Then track 1 of "Summer 08" is playing
    And the player says "Playing Metronomy - Summer 08\n\n▶ Metronomy - Summer 08"

  @monthly
  Scenario: Back leads to the player
    When I open the player
    And I queue "Love Letters"
    Then the player says "▶ Metronomy - Love Letters"
    When I press "📚 Library"
    And I press "💿 Albums"
    And I press "Metronomy"
    And I press "◀ Back"
    Then the player says "Artists"
    When I press "◀ Back"
    Then the player says "📚 Library: 3 albums"
    When I press "◀ Back"
    Then the player says "▶ Metronomy - Love Letters"

  Scenario: The player shows the cover of the album playing
    Given "Love Letters" has a cover
    And "Summer 08" has a cover
    When I open the player
    And I queue "Love Letters"
    And I queue "Summer 08"
    Then the player shows the cover of "Love Letters"
    When I press "⏭ Skip"
    Then the player shows the cover of "Summer 08"

  @monthly
  Scenario: Without a cover the player shows a record with the album's name
    Given I queue "The English Riviera"
    When I open the player
    Then the player shows a black record of "The English Riviera" by Metronomy, "what you really listen to"

  Scenario: An album of the Top 10 without a cover is a gold record, labelled with the playlist
    Given I heard "The English Riviera" from start to end 1 time, 10 days ago
    When I open the player
    And I press "📚 Library"
    And I press "📋 Playlists"
    And I press "Top 10"
    And I press "▶ Play"
    Then the player shows a gold record of "The English Riviera" by Metronomy, "Top 10"
    And the bot's profile picture is a gold record of "Top 10"

  @monthly
  Scenario: The cover stays while browsing
    Given "Love Letters" has a cover
    When I open the player
    And I queue "Love Letters"
    Then the player shows the cover of "Love Letters"
    When I press "📚 Library"
    And I press "💿 Albums"
    Then the player says "Artists"
    And the player shows the cover of "Love Letters"

  Scenario: Checking an album that doesn't play to the end removes it
    Given track 2 of "Summer 08" is damaged
    When I open the player
    And I press "📚 Library"
    And I press "💿 Albums"
    And I press "Metronomy"
    And I press "Summer 08"
    And I press "🩺 Check"
    Then the player says "Removed Metronomy - Summer 08: 02 Track 2.flac: doesn't play to the end\n\n⏹ Nothing is playing"
    When I press "📚 Library"
    And I press "💿 Albums"
    And I press "Metronomy"
    Then the bot offers "Love Letters" and "The English Riviera", not "Summer 08"

  @monthly
  Scenario: Checking a sound album says so
    When I open the player
    And I press "📚 Library"
    And I press "💿 Albums"
    And I press "Metronomy"
    And I press "Love Letters"
    And I press "🩺 Check"
    Then the player says "Metronomy - Love Letters: every track plays to the end.\n\n⏹ Nothing is playing"

  Scenario: Setting the volume with the bar
    When I open the player
    Then the volume bar shows "🟩🟩🟩🟩🟩🟩🟩🟩"
    When I tap volume level 3
    Then the volume bar shows "🟩🟩🟩⬜⬜⬜⬜⬜"
    And MPD's volume is 29
    When I tap volume level 8
    Then the volume bar shows "🟩🟩🟩🟩🟩🟩🟩🟩"
    And MPD's volume is 100

  Scenario: Marking the track playing as a highlight
    Given I queue "Love Letters"
    And the music is paused
    When I open the player
    Then the player says "⏸ Metronomy - Love Letters"
    When I press "⭐"
    Then the player says "⭐ Love Letters: 1. Track 1\n\n⏸ Metronomy - Love Letters"
    And the bot recorded that I highlighted track 1 of "Love Letters"
