Feature: Controlling the music from Telegram
  The bot does what dj does, for the people allowed to use it.

  Background:
    Given the library holds "Love Letters", "The English Riviera" and "Summer 08" by Metronomy
    And the Telegram bot runs for me

  Scenario: Queuing an album from the phone
    When I send "/queue Love Letters" to the bot
    Then the bot answers "Playing Metronomy - Love Letters"
    And "Love Letters" is playing

  Scenario: Strangers only learn their user id
    When a stranger sends "/queue Love Letters" to the bot
    Then the bot answers the stranger "Sorry, I don't know you. Your user id is 999."
    And nothing is playing
