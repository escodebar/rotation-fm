Feature: Controlling the music from Telegram
  The bot does what dj and the librarian do, for the people allowed to use it.
  Its menu: the player, the library, the guests.

  Background:
    Given the library holds "Love Letters", "The English Riviera" and "Summer 08" by Metronomy
    And the Telegram bot runs for me and my friend

  Scenario: The library, for an admin
    When I open the library
    Then the player says "📚 Library: 3 albums"
    And the bot offers "💿 Albums", "📋 Playlists", "📥 Import" and "⏳ Waiting (0)", not "🩺 Check"

  Scenario: dj records who played and skipped from the phone
    When I play "Love Letters" by Metronomy from the library
    Then "Love Letters" is playing
    When I press "⏭ Skip"
    Then nothing is playing
    And dj recorded "queued", then "skipped", done by me through Telegram

  Scenario: The curator records each playlist it makes, for whom
    Given I heard "Love Letters" from start to end 2 times, 10 days ago
    When I open the library
    And I press "📋 Playlists"
    And I press "Top 10"
    And I press "▶ Play"
    Then "Love Letters" is playing
    And the curator recorded "generated", then "generated", done by me through Telegram

  Scenario: Importing an album beets can't place
    Given "Night Thoughts" by Suede is in the incoming folder
    When I open the library
    And I press "📥 Import"
    Then the player says "Imported 0 album(s).\n1 I can't place; questions follow.\n\n📚 Library: 3 albums"
    And the bot asks "I can't place this one: Night Thoughts"
    When I press "Import as tagged"
    Then the question turns into "Imported Suede - Night Thoughts"
    And the librarian recorded "put on hold", then "imported", done by me through Telegram
    When I play "Night Thoughts" by Suede from the library
    Then "Night Thoughts" is playing

  Scenario: An imported album that doesn't play to the end is removed
    Given "Night Thoughts" by Suede is in the incoming folder, with track 2 damaged
    When I open the library
    And I press "📥 Import"
    Then the bot asks "I can't place this one: Night Thoughts"
    When I press "Import as tagged"
    Then the question turns into "Removed Suede - Night Thoughts: 02 Track 2.flac: doesn't play to the end"

  Scenario: Only who imports is asked about the albums
    Given "Night Thoughts" by Suede is in the incoming folder
    When I open the library
    And I press "📥 Import"
    Then the bot asks "I can't place this one: Night Thoughts"
    And my friend hears nothing from the bot

  Scenario: An import from the terminal asks everyone
    Given "Night Thoughts" by Suede is in the incoming folder
    When I import from the terminal
    Then the bot asks "I can't place this one: Night Thoughts"
    And the bot asks my friend "I can't place this one: Night Thoughts"

  Scenario: The albums waiting can be asked about again
    Given "Night Thoughts" by Suede is in the incoming folder
    When I import from the terminal
    And I open the library
    And I press "⏳ Waiting (1)"
    Then the player says "Waiting for a decision:"
    When I press "Night Thoughts"
    Then the bot asks "I can't place this one: Night Thoughts" again

  Scenario: A question already answered says so
    Given "Night Thoughts" by Suede is in the incoming folder
    When I open the library
    And I press "📥 Import"
    Then the bot asks "I can't place this one: Night Thoughts"
    When I press "Skip"
    And I press "Import as tagged" on the same question
    Then the question turns into "Already decided."

  Scenario: Tidying up forgets an album whose folder was deleted
    Given the folder of "Summer 08" was deleted by hand
    When I open the library
    And I press "🧹 Tidy up"
    Then the player says "Removed Metronomy - Summer 08: every file is missing\n\n📚 Library: 2 albums"
    And the librarian recorded "removed", done by me through Telegram

  Scenario: A folder copied in by hand joins the library
    Given "Night Thoughts" by Suede was copied into the music folder by hand
    When I open the library
    And I press "🧹 Tidy up"
    Then the bot asks "This folder isn't in the library: Night Thoughts"
    When I press "Import as tagged"
    Then the question turns into "Imported Suede - Night Thoughts"
    When I play "Night Thoughts" by Suede from the library
    Then "Night Thoughts" is playing

  Scenario: A folder copied in by hand is deleted, after asking once more
    Given "Night Thoughts" by Suede was copied into the music folder by hand
    When I open the library
    And I press "🧹 Tidy up"
    Then the bot asks "This folder isn't in the library: Night Thoughts"
    When I press "🗑 Delete"
    Then the question turns into "Delete Night Thoughts and its 3 tracks?"
    When I press "🗑 Yes, delete"
    Then the question turns into "Deleted Night Thoughts (3 tracks)"
    And the music folder holds no "Night Thoughts"
    And MPD doesn't know "Night Thoughts"

  @monthly
  Scenario: Anything else gets the menu
    When I send "/hello" to the bot
    Then the bot asks "/player shows the player"

  Scenario: A friend who comes over is let in for the night
    When a stranger sends "/player" to the bot
    Then the bot answers the stranger "I don't know you yet, so I've asked to let you in. Your user id is 999."
    And the bot asks "User 999 would like to use the bot."
    And the bot asks my friend "User 999 would like to use the bot."
    When I press "✅ Tonight"
    Then the question turns into "User 999: let in until 6:00 by User 111."
    And the bot tells my friend "User 999: let in until 6:00 by User 111."
    And the bot answers the stranger "You're in until 6:00 in the morning. /player shows the player."
    When the stranger plays "Love Letters" by Metronomy from the library
    Then "Love Letters" is playing

  Scenario: Guests see only the albums and playlists in the library
    Given a guest I let in for good
    When the guest opens the library
    Then the bot offers the guest "💿 Albums" and "📋 Playlists", not "📥 Import"

  Scenario: Someone refused isn't asked about again
    When a stranger sends "/player" to the bot
    And I press "❌ No"
    Then the bot answers the stranger "Sorry, you can't use this bot."
    When the stranger sends "/player" to the bot
    Then the bot answers the stranger "Sorry, I don't know you. Your user id is 999."
    And I was asked about the stranger once

  Scenario: Removing a guest
    Given a guest I let in for good
    When I send "/guests" to the bot
    Then the bot asks "Guests:\nUser 999, for good"
    When I press "❌ User 999"
    Then the question turns into "No guests."
    And the bot answers the guest "You're no longer a guest. Thanks for coming over!"
    When the guest sends "/player" to the bot
    Then the bot answers the guest "I don't know you yet, so I've asked to let you in. Your user id is 999."
