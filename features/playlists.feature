Feature: Playlists of the most played albums
  The playlists rank albums by how often they were heard from start to end:
  all time (Top 10, 50, 250) or recently (Flavor of the Month, Season, Year).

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
