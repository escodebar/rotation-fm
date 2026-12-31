Feature: Listening is counted album by album
  An album counts as played when it was heard from start to end.
  Choosing another album while one plays is a skip. Stopping is neither.

  Background:
    Given the library holds "Love Letters", "The English Riviera" and "Summer 08" by Metronomy

  Scenario: An album heard from start to end counts as played
    When I listen to "Love Letters" from start to end
    Then "Top 10" lists "Love Letters"

  Scenario: A pause in the middle still counts as heard from start to end
    When I start "Love Letters"
    And I pause for 3 seconds during track 1
    And I let it play to the end
    Then "Top 10" lists "Love Letters"

  Scenario: Stopping in the middle of an album doesn't count
    When I start "Love Letters"
    And I stop during track 2
    Then "Top 10" lists nothing

  Scenario: Switching to another album doesn't count for the first one
    When I start "Love Letters"
    And I queue "Summer 08"
    And I skip during track 2
    And I let it play to the end
    Then "Top 10" lists "Summer 08"

  Scenario: Pauses, the volume and why a track stopped are recorded
    When I start "Love Letters"
    And I pause for 2 seconds during track 1
    And I set the volume to 80
    And I stop during track 2
    Then the MPD tracker recorded "paused", "resumed" and "changed volume", in that order
    And the volume went from 100 to 80
    And the last track was interrupted because it was "stopped"
