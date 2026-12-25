Feature: Skipping to the next album

  Background:
    Given the library holds "Love Letters", "The English Riviera" and "Summer 08" by Metronomy

  @monthly
  Scenario: Skipping jumps to the first track of the next album
    Given I heard "Love Letters" from start to end 2 times, 10 days ago
    And I heard "Summer 08" from start to end 1 time, 10 days ago
    When I play "Top 10"
    And I skip during track 2
    Then track 1 of "Summer 08" is playing

  @monthly
  Scenario: Skipping the last album stops the music
    When I queue "Love Letters"
    And I skip
    Then nothing is playing

  @monthly
  Scenario: Skipping with nothing playing
    When I skip
    Then dj says "dj: nothing is playing"
