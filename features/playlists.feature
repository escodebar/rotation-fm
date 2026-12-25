Feature: Playlists made from what was listened to
  The top lists rank albums by how often they were heard from start to end:
  all time (Top 10, 50, 250) or recently (Flavor of the Month, Season, Year).
  The others find albums to give a chance, to remove, to rediscover, to buy.

  Background:
    Given the library holds "Love Letters", "The English Riviera" and "Summer 08" by Metronomy

  @monthly
  Scenario: Top 10 ranks albums by full plays
    Given I heard "Love Letters" from start to end 3 times, 10 days ago
    And I heard "Summer 08" from start to end 1 time, 10 days ago
    And I heard "The English Riviera" from start to end 2 times, 10 days ago
    Then "Top 10" lists "Love Letters", "The English Riviera" and "Summer 08"

  @monthly
  Scenario: Flavor of the Month only counts the last 30 days
    Given I heard "Love Letters" from start to end 4 times, 60 days ago
    And I heard "Summer 08" from start to end 1 time, 5 days ago
    Then "Flavor of the Month" lists "Summer 08"
    And "Top 10" lists "Love Letters" and "Summer 08"

  Scenario: Playing a playlist plays its albums one after the other
    Given I heard "Love Letters" from start to end 2 times, 10 days ago
    And I heard "Summer 08" from start to end 1 time, 10 days ago
    When I play "Top 10"
    Then "Love Letters" is playing
    And the queue holds "Love Letters", then "Summer 08"

  Scenario: Shuffling mixes the albums, never their tracks
    Given I heard "Love Letters" from start to end 2 times, 10 days ago
    And I heard "Summer 08" from start to end 1 time, 10 days ago
    And I heard "The English Riviera" from start to end 1 time, 10 days ago
    When I play "Top 10" shuffled
    Then each album in the queue has its tracks together and in order

  Scenario: A playlist with nothing played yet is empty
    When I play "Top 10"
    Then dj says "Top 10 is empty."
    And nothing is playing

  Scenario: Unplayed lists the albums not a track was heard of
    Given I heard track 1 of "Summer 08" to its end, 3 days ago
    Then "Unplayed" lists "Love Letters" and "The English Riviera"

  Scenario: Second Chance lists albums played once, a while ago
    Given I heard "Love Letters" from start to end 1 time, 60 days ago
    And I heard "Summer 08" from start to end 1 time, 5 days ago
    Then "Second Chance" lists "Love Letters"

  Scenario: Discarded lists albums skipped twice and never played
    Given I skipped "Summer 08" 2 times, 3 days ago
    And I skipped "Love Letters" 1 time, 3 days ago
    Then "Discarded" lists "Summer 08"

  Scenario: Forgotten lists old favourites not played in a year
    Given I heard "Love Letters" from start to end 3 times, 400 days ago
    And I heard "Summer 08" from start to end 3 times, 400 days ago
    And I heard "Summer 08" from start to end 1 time, 10 days ago
    Then "Forgotten" lists "Love Letters"

  Scenario: Keepers are albums that last, not a few weeks' favourite
    Given I heard "Love Letters" from start to end 1 time, 10 days ago
    And I heard "Love Letters" from start to end 1 time, 110 days ago
    And I heard "Love Letters" from start to end 1 time, 210 days ago
    And I heard "Summer 08" from start to end 5 times, 10 days ago
    Then "Keepers" lists "Love Letters"
