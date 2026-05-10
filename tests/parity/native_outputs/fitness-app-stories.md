# FitParent — Epics and Stories

## Epic 1: User Onboarding

**Description:** Get new users from app install to completing their first workout in under 5 minutes. Includes fitness assessment, goal setting, and optional calendar connection.

**Status:** Draft

---

### Story 1.1: Fitness Level Assessment

**As a** new user,
**I want to** complete a short fitness assessment when I first open the app,
**so that** I receive workout recommendations matched to my current fitness level.

**Acceptance Criteria:**

- [ ] Assessment consists of 5 or fewer multiple-choice questions
- [ ] Assessment completes in under 2 minutes for a typical user
- [ ] Results map to one of three levels: beginner, intermediate, advanced
- [ ] User can skip assessment and be assigned beginner by default
- [ ] Assessment results are stored and used to filter default workout view

**Implementation Tasks:**

- Build 5-question assessment flow with progress indicator
- Implement fitness level mapping logic
- Persist assessment result to user profile

---

### Story 1.2: Goal Setting

**As a** new user,
**I want to** select my primary fitness goals during onboarding,
**so that** the app surfaces workouts and messaging relevant to my motivation.

**Acceptance Criteria:**

- [ ] User can select one or more goals from: energy, weight, strength, consistency
- [ ] Goal selection screen appears after fitness assessment
- [ ] Selected goals are displayed in user profile settings
- [ ] Goal selection can be updated later in settings

**Implementation Tasks:**

- Design goal selection UI with multi-select
- Persist goals to user profile
- Wire goals to workout recommendation tags

---

### Story 1.3: First Workout Within 5 Minutes

**As a** new user,
**I want to** start my first workout immediately after completing onboarding,
**so that** I experience the app's value before being asked to do anything else.

**Acceptance Criteria:**

- [ ] Time from app open to first workout start is under 5 minutes
- [ ] A recommended first workout is surfaced at the end of onboarding
- [ ] The first workout is appropriate for the user's assessed fitness level
- [ ] User can skip onboarding and go directly to workout library

**Implementation Tasks:**

- Implement post-onboarding workout recommendation screen
- Measure and enforce 5-minute funnel completion time
- Add skip option at each onboarding step

---

### Story 1.4: Calendar Permission Request

**As a** new user,
**I want to** understand why the app needs calendar access before granting permission,
**so that** I feel confident granting access and understand the value I'll receive.

**Acceptance Criteria:**

- [ ] Permission request screen explains calendar integration value with concrete example
- [ ] User can skip calendar connection and proceed to app without it
- [ ] If denied, app functions normally with manual reminder settings
- [ ] Calendar connection can be initiated later from settings

**Implementation Tasks:**

- Design calendar permission value-explanation screen
- Implement OAuth2 flow for Google Calendar
- Implement Apple Calendar permission flow
- Handle denied permission state gracefully

---

## Epic 2: Workout Library

**Description:** Deliver a curated library of 50+ bodyweight workouts filterable by duration, space, and difficulty. Each workout includes warm-up, main routine, and cool-down.

**Status:** Draft

---

### Story 2.1: Filter Workouts by Duration

**As a** user,
**I want to** filter the workout library by duration,
**so that** I can find a workout that fits the time I have available.

**Acceptance Criteria:**

- [ ] Duration filter options: 10 min, 15 min, 20 min
- [ ] Filter is applied immediately without a separate confirm action
- [ ] Active filter state is visually indicated
- [ ] Workout count updates to reflect filtered results

**Implementation Tasks:**

- Implement duration filter component
- Tag each workout with exact duration
- Wire filter to workout list query

---

### Story 2.2: Filter by Space and Equipment

**As a** user,
**I want to** filter workouts by available space and equipment,
**so that** I only see workouts I can actually do in my current environment.

**Acceptance Criteria:**

- [ ] Space filter options: hotel room, small space, outdoor
- [ ] All workouts are equipment-free by default; filter is available but not required
- [ ] Filters can be combined (e.g., 10 min + hotel room)
- [ ] Hotel-room verified badge visible on qualifying workouts

**Implementation Tasks:**

- Add space and equipment metadata to workout schema
- Implement multi-filter combination logic
- Design hotel-room verified badge

---

### Story 2.3: View Workout Detail

**As a** user,
**I want to** see a complete workout description before starting,
**so that** I know what to expect and can decide if this workout is right for me.

**Acceptance Criteria:**

- [ ] Detail view shows: duration, difficulty, space requirements, exercise list
- [ ] Warm-up and cool-down sections are clearly labeled
- [ ] User can start the workout from the detail view
- [ ] User can save workout to favorites from detail view

**Implementation Tasks:**

- Design workout detail screen
- Implement exercise list with rep/set/duration details
- Add warm-up and cool-down section components

---

### Story 2.4: Execute Workout with Guided Timer

**As a** user,
**I want to** follow a guided, timed workout in the app,
**so that** I don't need to track time or remember exercise sequences myself.

**Acceptance Criteria:**

- [ ] Each exercise displays with name, visual demonstration, and countdown timer
- [ ] Audio cues signal transitions between exercises
- [ ] User can pause workout at any time
- [ ] Workout completion is recorded in progress tracking
- [ ] Workout runs without network connection once loaded

**Implementation Tasks:**

- Build guided workout execution screen with timer
- Add audio cue system
- Implement offline workout execution (pre-cache assets)
- Wire completion event to progress tracking

---

## Epic 3: Smart Scheduling

**Description:** Read user calendar to detect workout opportunities and deliver context-aware push notifications. Respect quiet hours and travel mode patterns.

**Status:** Draft

---

### Story 3.1: Calendar Gap Detection

**As a** traveling user,
**I want to** see calendar gaps where I could fit a workout,
**so that** I can exercise during time I didn't realise was available.

**Acceptance Criteria:**

- [ ] App detects calendar gaps of 10 minutes or longer
- [ ] Detected gaps are surfaced in the app's scheduling view
- [ ] Gap detection works offline when calendar was synced within the last 24 hours
- [ ] User can tap a gap to see suggested workouts that fit the window

**Implementation Tasks:**

- Implement gap detection algorithm on synced calendar data
- Build scheduling view showing today's gaps
- Implement 24-hour offline cache for calendar data

---

### Story 3.2: Smart Push Reminders

**As a** user,
**I want to** receive push notifications when a workout gap is detected in my calendar,
**so that** I don't miss exercise opportunities I would otherwise overlook.

**Acceptance Criteria:**

- [ ] Push notification is sent when a qualifying gap is detected
- [ ] Maximum 2 reminder notifications per day
- [ ] Notification includes gap duration and a suggested workout
- [ ] Tapping notification opens the suggested workout

**Implementation Tasks:**

- Implement push notification dispatch on gap detection
- Enforce 2-per-day notification cap with cooldown tracking
- Deep-link from notification to workout detail

---

### Story 3.3: Quiet Hours Configuration

**As a** user,
**I want to** set quiet hours during which I receive no push notifications,
**so that** I'm not disturbed at inappropriate times.

**Acceptance Criteria:**

- [ ] User can set start and end time for quiet hours
- [ ] Quiet hours setting is accessible from app settings
- [ ] No notifications are sent during quiet hours regardless of detected gaps
- [ ] Default quiet hours are 22:00–07:00

**Implementation Tasks:**

- Build quiet hours settings screen with time pickers
- Integrate quiet hours check into notification dispatch logic

---

## Epic 4: Progress Tracking

**Description:** Track workout streaks, personal records, and weekly summaries. Provide shareable progress cards.

**Status:** Draft

---

### Story 4.1: Workout Streak Tracking

**As a** user,
**I want to** see my current workout streak,
**so that** I'm motivated to maintain consistency.

**Acceptance Criteria:**

- [ ] Daily streak counter increments when at least one workout is completed per day
- [ ] Streak resets to zero if no workout is completed in a calendar day
- [ ] Streak is displayed prominently on the home screen
- [ ] Longest streak is stored as a personal record

**Implementation Tasks:**

- Implement streak calculation logic
- Display streak counter on home screen
- Store all-time longest streak

---

### Story 4.2: Weekly Summary

**As a** user,
**I want to** receive a weekly summary of my workout activity,
**so that** I can see progress over time and feel motivated.

**Acceptance Criteria:**

- [ ] Weekly summary shows: workouts completed, total minutes, streak, personal records broken
- [ ] Summary is available in the app every Monday for the previous week
- [ ] Summary card is shareable as an image
- [ ] Push notification delivers the summary on Monday morning

**Implementation Tasks:**

- Build weekly summary computation job (runs Sunday night)
- Design summary card with share functionality
- Schedule weekly summary push notification

---

## Epic 5: Community and Accountability

**Description:** Connect users into small cohorts of traveling parents for peer accountability. Weekly check-ins and streak sharing within cohort.

**Status:** Draft

---

### Story 5.1: Cohort Matching

**As a** new user who has completed onboarding,
**I want to** be matched with a cohort of other traveling parents,
**so that** I have peers who understand my constraints and can hold me accountable.

**Acceptance Criteria:**

- [ ] Cohort matching runs automatically after onboarding completes
- [ ] Cohort size is between 5 and 10 users
- [ ] Matching considers: travel frequency, fitness level, timezone
- [ ] User is notified when matched to a cohort

**Implementation Tasks:**

- Implement cohort matching algorithm
- Build cohort profile storage and assignment
- Send match notification

---

### Story 5.2: Weekly Cohort Check-In

**As a** cohort member,
**I want to** see my cohort's weekly workout activity,
**so that** I feel accountable to my peers and celebrate their progress.

**Acceptance Criteria:**

- [ ] Weekly check-in shows each cohort member's workouts completed that week
- [ ] Member names are displayed (first name only by default)
- [ ] Check-in nudge notification is sent on Sunday evening
- [ ] User can react to a cohort member's progress with an emoji

**Implementation Tasks:**

- Build cohort activity aggregation view
- Design cohort check-in screen
- Schedule Sunday nudge notification
- Implement emoji reaction system

---
