# FitParent — Epics and Stories

## Epic 1: User Onboarding

**Description:** Get new users from app install to completing their first workout in under 5 minutes. Covers fitness assessment, goal selection, and optional calendar connection.

**Status:** Draft

---

### Story 1.1: Fitness Level Assessment

**As a** new user,
**I want to** complete a quick fitness assessment at first launch,
**so that** the app recommends workouts appropriate for my current level.

**Acceptance Criteria:**

- [ ] Assessment has 5 or fewer questions
- [ ] Completes within 2 minutes for a typical user
- [ ] Results map to beginner, intermediate, or advanced
- [ ] User can skip and default to beginner level
- [ ] Results are used to set the default workout difficulty filter

**Implementation Tasks:**

- Build 5-question assessment UI with progress indicator
- Implement fitness level scoring and mapping logic
- Persist result to user profile in database

---

### Story 1.2: Goal Setting Flow

**As a** new user,
**I want to** select my fitness goals during onboarding,
**so that** the app tailors recommendations and motivational messaging to what matters to me.

**Acceptance Criteria:**

- [ ] User can choose one or more goals: energy, weight, strength, consistency
- [ ] Goal selection appears immediately after the fitness assessment
- [ ] Selected goals are visible in user settings
- [ ] Goals can be updated from settings at any time

**Implementation Tasks:**

- Design multi-select goal screen
- Store goals in user profile
- Wire goal tags to workout recommendation engine

---

### Story 1.3: Reach First Workout Within 5 Minutes

**As a** new user,
**I want to** start my first workout at the end of onboarding,
**so that** I experience the app's value before being asked to do anything else.

**Acceptance Criteria:**

- [ ] End-to-end time from app install to first workout start is under 5 minutes
- [ ] A recommended first workout is surfaced after onboarding completes
- [ ] The recommendation matches the user's fitness level
- [ ] User can skip any onboarding step without losing progress

**Implementation Tasks:**

- Implement post-onboarding workout recommendation screen
- Instrument funnel timing and alert when threshold is breached
- Add skip controls to each onboarding step

---

### Story 1.4: Calendar Connection Request

**As a** new user,
**I want to** understand the value of calendar access before being asked for permission,
**so that** I feel confident connecting my calendar.

**Acceptance Criteria:**

- [ ] Pre-permission screen shows a concrete example of calendar gap detection
- [ ] User can skip calendar connection and proceed to the app
- [ ] App works in a reduced mode if permission is denied
- [ ] Calendar can be connected later from settings

**Implementation Tasks:**

- Build calendar permission value explanation screen
- Implement Google Calendar OAuth2 flow
- Implement Apple Calendar permission flow
- Handle permission-denied state gracefully

---

## Epic 2: Workout Library

**Description:** A curated library of 50+ equipment-free bodyweight workouts filterable by duration, space, and difficulty, each with warm-up and cool-down.

**Status:** Draft

---

### Story 2.1: Filter Workouts by Duration

**As a** user,
**I want to** filter the workout library by how much time I have,
**so that** I only see workouts I can actually complete.

**Acceptance Criteria:**

- [ ] Filter options: 10 min, 15 min, 20 min
- [ ] Filter applies immediately without a separate confirm step
- [ ] Active filter is visually highlighted
- [ ] Result count updates to reflect current filter state

**Implementation Tasks:**

- Build duration filter component
- Tag each workout with its exact duration
- Wire filter controls to the workout list query

---

### Story 2.2: Filter by Space Requirements

**As a** user,
**I want to** filter workouts by available space,
**so that** I see only workouts I can do in my current environment.

**Acceptance Criteria:**

- [ ] Space filters: hotel room, small space, outdoor
- [ ] All workouts are equipment-free; filter is optional
- [ ] Filters can be combined (e.g., 10 min + hotel room)
- [ ] Hotel-room verified badge displays on qualifying workouts

**Implementation Tasks:**

- Add space and equipment metadata fields to workout schema
- Implement combined filter query logic
- Design hotel-room verified badge

---

### Story 2.3: View Workout Detail

**As a** user,
**I want to** preview a workout before starting it,
**so that** I can decide whether it suits me.

**Acceptance Criteria:**

- [ ] Detail screen shows duration, difficulty, space requirements, and exercise list
- [ ] Warm-up and cool-down sections are clearly labeled
- [ ] User can start the workout from the detail screen
- [ ] User can save the workout to favorites

**Implementation Tasks:**

- Design workout detail screen
- Build exercise list component with reps, sets, and duration
- Add warm-up and cool-down section headers

---

### Story 2.4: Guided Workout Execution

**As a** user,
**I want to** follow a guided, timed workout experience,
**so that** I can focus on exercising rather than tracking time.

**Acceptance Criteria:**

- [ ] Each exercise shows name, visual demo, and countdown timer
- [ ] Audio cues signal transitions between exercises
- [ ] User can pause the workout at any time
- [ ] Completion is automatically recorded in progress tracking
- [ ] Workout functions offline once loaded

**Implementation Tasks:**

- Build guided workout screen with exercise timer
- Implement audio cue system
- Enable offline workout execution via asset pre-caching
- Wire completion event to progress tracking service

---

## Epic 3: Smart Scheduling

**Description:** Detect calendar gaps and deliver context-aware push reminders with respect for quiet hours and travel patterns.

**Status:** Draft

---

### Story 3.1: Calendar Gap Detection

**As a** traveling user,
**I want to** see gaps in my calendar where a workout could fit,
**so that** I can exercise during time I didn't realise was free.

**Acceptance Criteria:**

- [ ] Gaps of 10 minutes or longer are surfaced in the scheduling view
- [ ] Gap detection works offline if calendar was synced within 24 hours
- [ ] Tapping a gap opens a list of workouts matching the available duration
- [ ] Scheduling view shows today's full gap timeline

**Implementation Tasks:**

- Implement gap detection algorithm on synced calendar data
- Build today's scheduling view
- Implement 24-hour local calendar cache

---

### Story 3.2: Context-Aware Push Reminders

**As a** user,
**I want to** receive a push notification when a workout window opens,
**so that** I don't miss opportunities I would otherwise overlook.

**Acceptance Criteria:**

- [ ] Notification fires when a qualifying calendar gap is detected
- [ ] Maximum 2 notifications per day
- [ ] Notification body names the gap duration and suggests a workout
- [ ] Tapping the notification deep-links to the suggested workout

**Implementation Tasks:**

- Implement push dispatch on gap detection events
- Track daily notification count and enforce 2-per-day cap
- Build notification deep-link handler

---

### Story 3.3: Quiet Hours Setting

**As a** user,
**I want to** configure quiet hours for push notifications,
**so that** I'm not disturbed outside appropriate times.

**Acceptance Criteria:**

- [ ] User can set quiet hours start and end times
- [ ] Quiet hours setting is accessible from app settings
- [ ] No notifications are sent during quiet hours
- [ ] Default quiet hours are 22:00–07:00

**Implementation Tasks:**

- Build quiet hours settings screen with time pickers
- Integrate quiet hours check into notification dispatch

---

## Epic 4: Progress Tracking

**Description:** Track streaks, personal records, and weekly summaries with shareable cards.

**Status:** Draft

---

### Story 4.1: Streak Tracking

**As a** user,
**I want to** see my current workout streak on the home screen,
**so that** maintaining consistency feels rewarding.

**Acceptance Criteria:**

- [ ] Streak increments when at least one workout is completed per day
- [ ] Streak resets to zero if no workout is logged in a calendar day
- [ ] Streak is displayed on the home screen
- [ ] All-time longest streak is stored as a personal record

**Implementation Tasks:**

- Implement streak calculation and reset logic
- Display streak counter on home screen
- Persist all-time longest streak record

---

### Story 4.2: Weekly Summary Card

**As a** user,
**I want to** receive a weekly summary of my workout activity,
**so that** I can see my progress and feel motivated to continue.

**Acceptance Criteria:**

- [ ] Weekly summary shows workouts completed, total minutes, streak, and records broken
- [ ] Summary is available in the app every Monday for the prior week
- [ ] Summary card can be shared as an image
- [ ] A push notification delivers the summary on Monday morning

**Implementation Tasks:**

- Build weekly summary computation job (runs Sunday night)
- Design shareable summary card
- Schedule and implement Monday morning notification

---

## Epic 5: Community and Accountability

**Description:** Small cohort groups of traveling parents for peer accountability, weekly check-ins, and streak sharing.

**Status:** Draft

---

### Story 5.1: Cohort Matching

**As a** new user who has completed onboarding,
**I want to** be automatically matched with a cohort of similar travelers,
**so that** I have accountability partners who understand my constraints.

**Acceptance Criteria:**

- [ ] Matching runs automatically after onboarding completes
- [ ] Cohort size is 5–10 users
- [ ] Matching considers travel frequency, fitness level, and timezone
- [ ] User receives a notification when matched to a cohort

**Implementation Tasks:**

- Implement cohort matching algorithm
- Build cohort storage and user-cohort association
- Send cohort assignment notification

---

### Story 5.2: Weekly Cohort Check-In

**As a** cohort member,
**I want to** see my cohort's weekly workout activity,
**so that** I feel accountable and can celebrate peers' progress.

**Acceptance Criteria:**

- [ ] Check-in view shows each member's workouts completed that week
- [ ] First names are displayed by default
- [ ] A nudge notification is sent on Sunday evening
- [ ] User can react to a member's progress with an emoji

**Implementation Tasks:**

- Build cohort activity aggregation and display
- Design cohort check-in screen
- Schedule Sunday nudge notification
- Implement emoji reaction feature

---
