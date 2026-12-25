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

  Scenario: Importing an album beets can't place
    Given "Night Thoughts" by Suede is in the incoming folder
    When I send "/import" to the bot
    Then the bot answers "Imported 0 album(s).\n1 I can't place; questions follow."
    And the bot asks "I can't place this one: Night Thoughts"
    When I press "Import as tagged"
    Then the question turns into "Imported Suede - Night Thoughts"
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

  Scenario: Strangers only learn their user id
    When a stranger sends "/queue Love Letters" to the bot
    Then the bot answers the stranger "Sorry, I don't know you. Your user id is 999."
    And nothing is playing
