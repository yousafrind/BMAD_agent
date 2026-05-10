# FitParent — Product Requirements Document

## Overview

FitParent is a mobile fitness application that helps busy traveling parents maintain
consistent exercise habits. The product targets the gap between "wants to exercise"
and "has time/equipment to exercise" for professionals who travel 5–15 nights/month.

**Version:** 1.0  
**Status:** Draft  
**Author:** BMAD Product Team

## Problem Statement

Business-traveling parents face a compound problem: irregular schedules destroy
workout planning, hotel infrastructure is unreliable, and existing fitness apps
are optimized for gym-goers with 45–60 minute windows. The result is an 80%+
dropout rate from fitness routines within the first month of regular travel.

No current product addresses the intersection of: short workouts + hotel
compatibility + calendar-aware scheduling + parent-peer accountability.

## Goals

### In Scope
- Deliver 10–20 minute equipment-free workouts suitable for hotel rooms
- Integrate with iOS and Google Calendar to detect scheduling opportunities
- Send context-aware reminders based on detected calendar gaps
- Track workout streaks, personal records, and weekly summaries
- Provide a community feature connecting traveling-parent cohorts

### Non-Goals (v1)
- Nutrition or meal planning
- Live video coaching
- Wearable device integration (deferred to v2)
- Corporate admin dashboard (deferred to v2)

## User Personas

### Primary: Alex, the Road-Warrior Parent
- Age 38, two kids (8 and 11)
- Travels 10 nights/month, primarily domestic
- Works in B2B sales; unpredictable schedule changes common
- Exercises when home; travel kills the habit
- Motivation: energy levels, longevity, modeling behavior for children

### Secondary: Jordan, the Flexible-Schedule Parent
- Age 34, one toddler
- Works remotely, childcare creates time fragmentation
- Needs quick workouts during nap times or between calls
- Occasional travel (2–3 nights/month)

## Functional Requirements

### FR-01: Workout Library
- 50+ bodyweight workout routines at launch
- Duration filter: 10 min, 15 min, 20 min
- Equipment filter: none required
- Space filter: hotel room, small space, outdoor
- Difficulty levels: beginner, intermediate, advanced
- Each workout includes warm-up and cool-down

### FR-02: Calendar Integration
- OAuth2 connection to Google Calendar and Apple Calendar
- Read-only access; no write permissions required
- Gap detection algorithm: surfaces windows ≥ 10 minutes between events
- Works offline when calendar last synced ≤ 24h ago

### FR-03: Smart Reminders
- Push notification engine based on calendar gap detection
- User-configurable quiet hours
- "Travel mode" auto-detects hotel check-in patterns and adjusts timing
- Maximum 2 reminders per day to prevent notification fatigue

### FR-04: Progress Tracking
- Daily and weekly streak counters
- Personal records per workout type
- Weekly summary card (shareable to social)
- Monthly trend chart

### FR-05: Onboarding
- Fitness level assessment (5 questions, < 2 minutes)
- Goal setting: energy, weight, strength, consistency
- First workout within 5 minutes of app install
- Calendar permission prompt with clear value explanation

### FR-06: Community
- Cohort matching: groups of 5–10 users with similar travel frequency
- Weekly cohort check-in nudge
- Streak sharing within cohort
- No public social feed in v1

## Non-Functional Requirements

### Performance
- App cold start < 2 seconds on 3-year-old mid-range devices
- Workout video load < 3 seconds on LTE
- Calendar sync < 5 seconds

### Reliability
- 99.5% uptime SLA
- Offline workout execution (no network required during workout)
- Calendar data cached locally for 24 hours

### Security
- Calendar access is read-only; no event data stored server-side
- Health data (workout logs) encrypted at rest (AES-256)
- GDPR and CCPA compliant

### Accessibility
- WCAG 2.1 AA compliance
- VoiceOver / TalkBack support for workout instructions

## User Stories

### Onboarding
- As a new user, I want to complete setup in under 5 minutes so I can start my first workout immediately.
- As a new user, I want to connect my calendar so the app knows when I have time to exercise.

### Workout Execution
- As a user, I want to filter workouts by duration so I can fit exercise into a 10-minute gap.
- As a user, I want hotel-room-verified workouts so I know they won't disturb neighbors.

### Smart Scheduling
- As a traveling user, I want calendar-based reminders so I never miss a workout opportunity.
- As a user, I want to set quiet hours so I don't get reminders at 11pm.

### Progress
- As a user, I want to see my streak so I'm motivated to maintain consistency.
- As a user, I want a weekly summary so I can celebrate progress.

## Success Metrics

| KPI | Baseline | Target (6mo) | Measurement |
|-----|---------|--------------|-------------|
| 30-day retention | N/A | ≥ 55% | Cohort analysis |
| DAU/MAU | N/A | ≥ 35% | Analytics |
| Sessions/travel week | N/A | ≥ 3 | Event tracking |
| Time to first workout | N/A | < 5 min | Funnel analysis |
| NPS | N/A | ≥ 45 | In-app survey |
| Premium conversion | N/A | ≥ 8% | Subscription data |

## Risks and Mitigations

| Risk | Impact | Probability | Mitigation |
|------|--------|-------------|------------|
| Calendar permission denial | High | High | Make optional; show value preview |
| Content library insufficient | Medium | Medium | 50 workouts at launch minimum |
| Community cold start | High | High | Seed with 500-user beta cohort |
| App store discoverability | Medium | Medium | ASO strategy + niche keyword targeting |

## Open Questions

1. Should Apple Watch be in v1 given the traveling-parent persona's high iPhone penetration?
2. What cohort size optimizes accountability without reducing intimacy?
3. Should corporate wellness be a v1 feature or post-launch partnership?
4. How should the app handle timezone changes for reminder scheduling?

## Dependencies

- Calendar API integrations (Google, Apple) — requires OAuth app approval
- Video CDN for workout content delivery
- Push notification service (FCM / APNs)
- Analytics platform

## Appendix

### Competitive Matrix

| Feature | FitParent | Peloton | Nike TC | Seven |
|---------|-----------|---------|---------|-------|
| < 15 min workouts | Yes | No | Partial | Yes |
| No equipment | Yes | No | Yes | Yes |
| Calendar integration | Yes | No | No | No |
| Travel community | Yes | No | No | No |
| Hotel-room verified | Yes | No | No | No |
