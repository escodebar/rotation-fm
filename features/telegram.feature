Feature: Controlling the music from Telegram
  The bot does what dj does, for the people allowed to use it.

  Background:
    Given the library holds "Love Letters", "The English Riviera" and "Summer 08" by Metronomy
    And the Telegram bot runs for me and my friend

  @monthly
  Scenario: Queuing an album from the phone
    When I send "/queue Love Letters" to the bot
    Then the bot answers "Playing Metronomy - Love Letters"
    And "Love Letters" is playing

  @monthly
  Scenario: Choosing a playlist with a button, also one never played
    Given I heard "Love Letters" from start to end 2 times, 10 days ago
    When I send "/play" to the bot
    Then the bot asks "Which playlist?"
    When I press "Top 10"
    Then the bot answers "Playing Top 10: Metronomy - Love Letters"
    And "Love Letters" is playing

  @monthly
  Scenario: Playing a playlist by name
    Given I heard "Summer 08" from start to end 1 time, 10 days ago
    When I send "/play top 10" to the bot
    Then the bot answers "Playing Top 10: Metronomy - Summer 08"

  @monthly
  Scenario: Skipping from the phone
    When I send "/queue Love Letters" to the bot
    And I send "/skip" to the bot
    Then the bot answers "That was the last album."
    And nothing is playing

  Scenario: dj records who skipped from the phone
    When I send "/queue Love Letters" to the bot
    And I send "/skip" to the bot
    Then the bot answers "That was the last album."
    And dj recorded "queued", then "skipped", done by me through Telegram

  Scenario: The curator records each playlist it makes, for whom
    Given I heard "Love Letters" from start to end 2 times, 10 days ago
    When I send "/play top 10" to the bot
    Then the bot answers "Playing Top 10: Metronomy - Love Letters"
    And the curator recorded "generated", done by me through Telegram

  Scenario: Importing an album beets can't place
    Given "Night Thoughts" by Suede is in the incoming folder
    When I send "/import" to the bot
    Then the bot answers "Imported 0 album(s).\n1 I can't place; questions follow."
    And the bot asks "I can't place this one: Night Thoughts"
    When I press "Import as tagged"
    Then the question turns into "Imported Suede - Night Thoughts"
    And the librarian recorded "put on hold", then "imported", done by me through Telegram
    When I send "/queue Night Thoughts" to the bot
    Then "Night Thoughts" is playing

  Scenario: An imported album that doesn't play to the end is removed
    Given "Night Thoughts" by Suede is in the incoming folder, with track 2 damaged
    When I send "/import" to the bot
    Then the bot asks "I can't place this one: Night Thoughts"
    When I press "Import as tagged"
    Then the question turns into "Removed Suede - Night Thoughts: 02 Track 2.flac: doesn't play to the end"

  Scenario: Only who imports is asked about the albums
    Given "Night Thoughts" by Suede is in the incoming folder
    When I send "/import" to the bot
    Then the bot asks "I can't place this one: Night Thoughts"
    And my friend hears nothing from the bot

  Scenario: An import from the terminal asks everyone
    Given "Night Thoughts" by Suede is in the incoming folder
    When I import from the terminal
    Then the bot asks "I can't place this one: Night Thoughts"
    And the bot asks my friend "I can't place this one: Night Thoughts"

  Scenario: A question already answered says so
    Given "Night Thoughts" by Suede is in the incoming folder
    When I send "/import" to the bot
    Then the bot asks "I can't place this one: Night Thoughts"
    When I press "Skip"
    And I press "Import as tagged" on the same question
    Then the question turns into "Already decided."

  @monthly
  Scenario: Unknown commands get the help
    When I send "/hello" to the bot
    Then the bot asks "/play <playlist> regenerates a playlist and plays it."

  Scenario: A friend who comes over is let in for the night
    When a stranger sends "/queue Love Letters" to the bot
    Then the bot answers the stranger "I don't know you yet, so I've asked to let you in. Your user id is 999."
    And nothing is playing
    And the bot asks "User 999 would like to use the bot."
    And the bot asks my friend "User 999 would like to use the bot."
    When I press "✅ Tonight"
    Then the question turns into "User 999: let in until 6:00 by User 111."
    And the bot tells my friend "User 999: let in until 6:00 by User 111."
    And the bot answers the stranger "You're in until 6:00 in the morning. /start shows the player."
    When the stranger sends "/queue Love Letters" to the bot
    Then "Love Letters" is playing

  Scenario: Guests can't import
    Given a guest I let in for good
    When the guest sends "/import" to the bot
    Then the bot answers the guest "Only admins can do that."

  Scenario: Someone refused isn't asked about again
    When a stranger sends "/skip" to the bot
    And I press "❌ No"
    Then the bot answers the stranger "Sorry, you can't use this bot."
    When the stranger sends "/skip" to the bot
    Then the bot answers the stranger "Sorry, I don't know you. Your user id is 999."
    And I was asked about the stranger once

  Scenario: Removing a guest
    Given a guest I let in for good
    When I send "/guests" to the bot
    Then the bot asks "Guests:\nUser 999, for good"
    When I press "❌ User 999"
    Then the question turns into "No guests."
    And the bot answers the guest "You're no longer a guest. Thanks for coming over!"
    When the guest sends "/queue Love Letters" to the bot
    Then nothing is playing
