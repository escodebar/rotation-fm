Feature: Queuing an album
  A queued album plays after the current one, then the playlist goes on.
  With nothing playing, it plays right away.

  Background:
    Given the library holds "Love Letters", "The English Riviera" and "Summer 08" by Metronomy

  @monthly
  Scenario: With nothing playing, the album plays right away
    When I queue "Love Letters"
    Then "Love Letters" is playing

  @monthly
  Scenario: While a playlist plays, the album comes next and the playlist goes on
    Given I heard "Love Letters" from start to end 2 times, 10 days ago
    And I heard "Summer 08" from start to end 1 time, 10 days ago
    When I play "Top 10"
    And I queue "The English Riviera"
    Then the queue holds "Love Letters", then "The English Riviera", then "Summer 08"

  Scenario: An album heard to the end doesn't play again after the next one
    When I listen to "Love Letters" from start to end
    And I listen to "The English Riviera" from start to end
    Then "Love Letters" was heard from start to end 1 time
    And nothing is playing

  @monthly
  Scenario: After stopping in the middle, the queued album plays
    When I start "Love Letters"
    And I stop during track 2
    And I queue "Summer 08"
    Then "Summer 08" is playing
    And the queue holds "Summer 08"
