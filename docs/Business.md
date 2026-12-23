# Business Overview — Trend Arbitrage & Zero-Day Response

**Author:** Octavio Pérez Bravo  
**Audience:** Business stakeholders, marketing operations teams, product reviewers, academic evaluators  
**Purpose:** A complete, plain-language account of what this system does, why it was built, how it creates business value, and the marketing concepts it operates on. No promotional language is used. Every claim describes observable system behavior.

---

## Table of Contents

1. [What This System Is](#1-what-this-system-is)
2. [The Business Problem](#2-the-business-problem)
3. [The Core Concept: Trend Arbitrage](#3-the-core-concept-trend-arbitrage)
4. [The Core Concept: Zero-Day Response](#4-the-core-concept-zero-day-response)
5. [What a Market Signal Is](#5-what-a-market-signal-is)
6. [Signal-to-Noise Ratio in Marketing Data](#6-signal-to-noise-ratio-in-marketing-data)
7. [Intent Signals and Why They Matter](#7-intent-signals-and-why-they-matter)
8. [Topic Clusters — Organizing Signals into Themes](#8-topic-clusters--organizing-signals-into-themes)
9. [The Market Pressure Index (MPI)](#9-the-market-pressure-index-mpi)
10. [Weighted Scoring — Why Sources Are Not Equal](#10-weighted-scoring--why-sources-are-not-equal)
11. [Velocity — Detecting Acceleration, Not Just Volume](#11-velocity--detecting-acceleration-not-just-volume)
12. [Audience Segmentation and Golden Records](#12-audience-segmentation-and-golden-records)
13. [Programmatic Advertising and Bid Adjustment](#13-programmatic-advertising-and-bid-adjustment)
14. [The Audience Proxy](#14-the-audience-proxy)
15. [Playbooks — Predetermined Automated Responses](#15-playbooks--predetermined-automated-responses)
16. [Alert Rules — Human Notification Layer](#16-alert-rules--human-notification-layer)
17. [The Full Data Flow (Business View)](#17-the-full-data-flow-business-view)
18. [Performance Measurement and Attribution](#18-performance-measurement-and-attribution)
19. [The Feedback Loop and Calibration](#19-the-feedback-loop-and-calibration)
20. [Share of Voice and First-Mover Positioning](#20-share-of-voice-and-first-mover-positioning)
21. [What the Dashboard Shows and Why](#21-what-the-dashboard-shows-and-why)
22. [Configuring the System for a Specific Business](#22-configuring-the-system-for-a-specific-business)
23. [Operational Requirements](#23-operational-requirements)
24. [Costs and Cost Drivers](#24-costs-and-cost-drivers)
25. [Limitations and What This System Does Not Do](#25-limitations-and-what-this-system-does-not-do)
26. [Risk Considerations](#26-risk-considerations)
27. [Glossary of Marketing and Business Terms](#27-glossary-of-marketing-and-business-terms)

---

## 1. What This System Is

Trend Arbitrage & Zero-Day Response is a software system that monitors public discourse across six data sources — news publications, LinkedIn, Reddit, Twitter, RSS feeds, and web scrapers — identifies topic areas generating unusually high attention, and initiates advertising responses on Google Ads and Meta within minutes of detecting that attention.

The system does not predict future market movements. It measures what is already happening, classifies whether it represents an opportunity or a threat, quantifies how much pressure a topic is generating, and surfaces the result as an actionable segment for advertising platforms when the pressure crosses a configurable threshold.

The name reflects two operating principles. **Trend arbitrage** refers to the act of acting on a trend before it is widely recognized, capturing a window of lower-cost advertising inventory before competition for that audience intensifies. **Zero-day response** refers to the operational target: executing a campaign response on the same day a trend is detected, rather than the following day or week after it has been processed through a standard planning cycle.

---

## 2. The Business Problem

Digital advertising campaigns are typically planned in weekly or biweekly cycles. A marketing team reviews performance data, identifies trends, prepares creative assets, obtains approvals, and activates the campaign. By the time the campaign runs, the trend that motivated it may have already peaked.

This lag creates two categories of loss:

**Missed opportunity:** A competitor who detects and acts on a trending topic two hours before your team does will capture that audience at lower cost. In real-time bidding markets, early entrants bid against less competition, reducing cost-per-click. Later entrants bid into a market where demand has already been established, paying more for the same impressions.

**Misallocated spend:** Budget allocated to campaigns based on last week's data funds activity against topics that may no longer be generating active audience interest. Without a continuous signal feed, there is no mechanism to reallocate spend toward topics that have gained momentum since the last planning session.

The system addresses both categories by replacing the weekly planning cycle with a continuously updated feed of market pressure measurements, and by attaching automated responses to those measurements so that the time between detection and campaign activation is measured in minutes rather than days.

---

## 3. The Core Concept: Trend Arbitrage

Arbitrage, in financial markets, is the practice of exploiting a price difference for the same asset in two different markets. A trader who can buy an asset at $100 in one market and immediately sell it at $102 in another captures $2 per transaction before the price difference closes.

**Trend arbitrage** applies the same logic to advertising inventory. The "price difference" is not a dollar amount — it is the gap between when an audience becomes active around a topic and when the advertising market recognizes that the audience is active.

When a major AI chip shortage is announced, there is a brief window — measured in hours — during which:
- Audiences actively searching for "GPU availability," "H100 alternatives," or "data center procurement" are growing rapidly
- Advertiser demand for those keyword categories has not yet caught up with audience demand
- Cost-per-click and CPM (cost per thousand impressions) are at their pre-spike baseline

An advertiser who enters that keyword category during this window acquires audience attention at below-market rates relative to what those rates will become once the news cycle is fully priced in. After several hours or days, competing advertisers recognize the same trend, raise their bids, and the cost of reaching that audience increases accordingly.

The system is designed to identify these windows and initiate bids before they close. The five-minute processing cycle is not arbitrary; it reflects the typical window before major technology news events are picked up by the broader advertising market.

---

## 4. The Core Concept: Zero-Day Response

The term "zero-day" originates in cybersecurity, where it refers to a software vulnerability that is exploited on the day it is discovered — before the vendor has had time to issue a patch. The attacker acts within the zero-day window before defenses are updated.

In marketing, a **zero-day response** means activating a campaign response on the same calendar day that a triggering market event occurs. This is a departure from the standard planning model, where a marketing event (a competitor announcement, a regulatory ruling, a viral news story) is observed, discussed in a planning meeting, routed through creative and legal review, and deployed in the following week's campaign cycle.

The cost of this delay is measurable. An advertiser who responds to a viral AI story on Tuesday, when it peaks, pays less per click than an advertiser who responds on Friday, when the story has attracted a week's worth of competing advertisers. The system's objective is to compress the response window from days to minutes.

A zero-day response does not require human involvement in every case. The playbook system allows a marketing operations team to pre-approve responses for defined conditions. When those conditions are met, the response executes automatically. Human judgment is applied once, when the playbook is configured and tested, rather than on every individual event.

---

## 5. What a Market Signal Is

A **market signal** in this system is any piece of published text — a news article, a Reddit post, a LinkedIn update, a tweet, or a scraped web page — that provides evidence of attention, activity, or sentiment around a defined topic.

Signals are not inherently meaningful in isolation. A single tweet mentioning "GPU shortage" could be an industry analyst, a frustrated gamer, or an automated news aggregator. What matters is the aggregate: when 200 independent signals from multiple distinct sources all reference GPU supply constraints within a 60-minute window, that is evidence of real market attention.

Each signal is processed by a language model and classified along three dimensions. By default the model is Qwen, which runs on the operator's own machine; a second local model, Gemma, checks each topic that raises an alert. Claude can be used instead through configuration.

**Category — what type of business event does this represent?**
- **Opportunity**: The signal indicates a positive market development that a business could capitalize on (demand increase, competitor failure, new market opening)
- **Threat**: The signal indicates a negative development that a business should monitor or respond defensively to (competitor advantage, regulatory risk, supply disruption)
- **Noise**: The signal does not carry actionable business information, even if it discusses a relevant topic

**Sentiment — what is the tone?**
- **Positive**: The signal expresses a favorable view of the topic
- **Negative**: The signal expresses an unfavorable view
- **Neutral**: The signal reports factually without a discernible evaluative stance

**Urgency — how time-sensitive is the underlying development?**
- **High**: The development is breaking news or time-constrained (regulatory deadlines, product launches, supply disruptions)
- **Medium**: The development is ongoing but not immediately time-critical
- **Low**: The development is a slowly emerging trend

It is important to note that category and sentiment are independent dimensions. A competitor securing a major partnership is a **positive** signal in sentiment (the reporting is enthusiastic) but a **threat** in category (it strengthens a competitor's position). The system tracks both dimensions separately because they serve different downstream functions: sentiment affects the MPI score; category affects which playbooks are triggered.

---

## 6. Signal-to-Noise Ratio in Marketing Data

The **signal-to-noise ratio** is a concept from physics and engineering that describes the proportion of a data stream that carries meaningful information relative to the proportion that is random or irrelevant. In a noisy environment, the challenge is not gathering data — it is identifying which data is meaningful.

In public social media and news data, noise is pervasive. A keyword search for "AI chips" will return:
- Earnings reports and analyst commentary (high-quality signals)
- Product reviews from consumers (moderate-quality signals)
- Automated news aggregators republishing the same story (redundant signals)
- Memes, jokes, and tangentially related content (noise)
- Bot-generated content (noise with distribution)

The system addresses noise in three ways:

**1. Semantic classification:** Rather than counting mentions of a keyword, the LLM classifier reads the signal in context and determines whether it constitutes a meaningful business signal. A post that contains "GPU" in the context of a gaming joke is classified as noise and excluded from MPI calculation.

**2. Source weighting:** Sources with editorial review processes (news publications) are weighted more heavily than unmoderated community platforms (Twitter). This reflects the observation that noise is more prevalent in platforms with lower publishing barriers.

**3. Volume thresholding:** The MPI score must exceed 0.72 before a topic generates an actionable segment. Below this threshold, the topic is monitored but no automated actions are taken. This prevents the system from activating campaigns based on an isolated spike in low-quality signals.

The result is that only signals classified as "opportunity" or "threat" contribute to MPI calculation. Signals classified as "noise" are stored but excluded from scoring.

---

## 7. Intent Signals and Why They Matter

An **intent signal** is a piece of observable data that indicates a consumer's likelihood to take a specific action — typically a purchase, a subscription, or an inquiry. Marketers distinguish between:

**Brand intent signals:** Evidence that a consumer is researching a specific brand ("Nike running shoes review")

**Category intent signals:** Evidence that a consumer is researching a product category without brand specificity ("running shoes for marathons")

**Market-level intent signals:** Evidence that a large audience segment is becoming active around a topic, without indicating a specific purchase decision

This system operates on market-level intent signals. When 200 news articles discuss GPU shortages, those articles indicate that a large audience of data center procurement managers, cloud architects, and enterprise IT decision-makers is actively following that topic. This audience is in a receptive state for advertising from GPU suppliers, cloud platforms, and related vendors — not because any individual has clicked on a purchase page, but because the aggregate discourse indicates active market consideration.

Market-level intent signals are distinct from behavioral signals (search history, purchase history) because they operate at the collective level rather than the individual level. They do not identify specific consumers; they identify topic areas where audience attention is concentrated. Advertising against concentrated attention is more efficient than advertising against broad categories, because the audience is already in a relevant mindset.

---

## 8. Topic Clusters — Organizing Signals into Themes

A **topic cluster** is a defined area of market discourse that the system tracks as a unit. All signals related to that cluster are aggregated together when computing MPI scores.

The system ships with five default topic clusters, chosen to illustrate different market dynamics and sentiment profiles:

| Cluster | What It Tracks | Sentiment Profile |
|---------|---------------|-------------------|
| **AI Chips** | GPU supply chain, semiconductor capacity, data center procurement | 75% positive (demand-driven; growth story) |
| **LLM Regulation** | AI legislation, compliance requirements, government inquiries | 25% positive (risk-dominated; threat to AI businesses) |
| **Generative AI Tools** | Enterprise software adoption, developer tools, productivity applications | 80% positive (adoption acceleration) |
| **Autonomous Vehicles** | Robotaxi expansion, safety regulations, fleet adoption | 55% positive (mixed; regulatory uncertainty offsets growth) |
| **Open-Source Models** | Model releases, benchmark results, enterprise adoption | 70% positive (capability growth; commoditization of AI) |

These five clusters demonstrate a key operational reality: topics with the same general domain (all five are within the AI sector) can have materially different sentiment profiles and MPI trajectories. A single campaign strategy does not apply across all five. AI Chips signals in 2024 were predominantly opportunity-oriented (demand exceeds supply); LLM Regulation signals were predominantly threat-oriented (compliance cost and market access risk).

The system's cluster configuration page allows businesses to define their own topic clusters, replacing or supplementing the defaults with clusters specific to their competitive landscape, product categories, or market geography.

---

## 9. The Market Pressure Index (MPI)

The **Market Pressure Index** is a composite score, ranging from 0.0 to 1.0, that quantifies how much attention and momentum a topic cluster is generating at a given moment in time.

The term "pressure" is used deliberately. Pressure, in the physical sense, is a force applied over an area. In this context, market pressure describes the force of attention being applied to a topic — how many independent voices are discussing it, how quickly that discussion is accelerating, and whether the tone of that discussion is positive or negative.

**The three components of MPI:**

**Volume (weighted 40%):**  
The count of signals within the measurement window, adjusted by the credibility weight of each source and divided by the topic's usual count, up to a maximum of 1. A news article counts for more than a tweet, reflecting the editorial processes involved.

**Velocity (weighted 35%):**  
The growth in signal count over the last 15 minutes compared with the 15 minutes before, limited to between 0 and 1. A topic that received 5 signals in the previous 15 minutes and 15 in the current 15 minutes has tripled, which gives the maximum velocity score. Velocity distinguishes an emerging trend (rising signal count) from an established discussion (stable signal count) and from a fading story (declining signal count).

**Sentiment (weighted 25%):**  
The proportion of signals expressing a positive view. As a consequence, a topic with only negative signals cannot score above 0.75.

These weights are stored in `config/mpi_weights.json` and can be changed without a code deploy.

**The 0.72 threshold:**  
By default, the system creates an actionable segment (Golden Record) only when MPI reaches 0.72. This is an initial value chosen by judgment. It has not been derived from campaign results, because no campaign has been run. In simulations with no real trend, this threshold produced 20 to 37 false alerts per topic per day, so it should be reviewed with real data before any automated spending (see the [thesis](thesis/Thesis.pdf), chapter 9). The weekly calibration cycle can propose a different value once performance data exists.

**The score is capped at 1.0:**  
Without a cap, a major news event could produce MPI scores in the hundreds, making the threshold meaningless. Capping at 1.0 normalizes the score to a fixed range and preserves the interpretability of the 0.72 boundary regardless of the absolute volume of signals.

---

## 10. Weighted Scoring — Why Sources Are Not Equal

Not all sources that discuss a topic contribute equally to market pressure. A Reuters article reporting a GPU supply shortage has different credibility and reach than a tweet making the same claim. The system assigns a credibility weight to each source type, and these weights multiply the signal count when computing the volume component of MPI.

**Source weights:**

| Source | Weight | Basis for Weight |
|--------|--------|-----------------|
| News publications | 1.2 | Editorial review, institutional accountability, broad readership |
| LinkedIn | 1.1 | Professional context, lower noise, B2B relevance |
| Reddit | 1.0 | Community sentiment baseline; includes noise but represents genuine public opinion |
| Twitter | 0.9 | High volume but elevated noise; includes bots, automated accounts, and low-effort content |
| Web scrapers | 0.8 | Unverified sources; no editorial filter; useful but lower reliability |
| RSS feeds | 0.7 | Frequently syndicated or republished content; lower weight to avoid double-counting |

These weights are stored in an external configuration file (`config/source_weights.json`) rather than in the application code. The weekly calibration cycle can propose revisions to these weights based on observed performance data. If campaigns triggered primarily by Reddit signals consistently underperform campaigns triggered primarily by news signals, the calibration algorithm will propose lowering Reddit's weight. A human reviewer approves or rejects the proposed change before it takes effect.

---

## 11. Velocity — Detecting Acceleration, Not Just Volume

**Velocity** in this context describes the rate of change in signal volume over time. Two topic clusters can have the same total signal count over a 60-minute window but different velocities:

- Cluster A: 5 signals per 5-minute bucket, steady across all 12 buckets
- Cluster B: 2 signals per bucket for the first nine buckets, then 16, 18, and 20 signals in the last three buckets

Both clusters generated 60 signals total. Cluster B's velocity — the ratio of recent signal count to prior signal count — is approximately 9.0, indicating a significant acceleration. Cluster A's velocity is 1.0, indicating a stable but not accelerating discussion.

Velocity is relevant because trend arbitrage opportunities are largest at the inflection point — when a topic is beginning to accelerate but before the broader market has adjusted its advertising spend to account for that acceleration. A topic at stable high volume is already well-known; the opportunity cost of being late is lower. A topic accelerating from low to high volume represents the early stage of the window.

The system computes velocity as the ratio of signal count in the most recent 15-minute window to signal count in the preceding 15-minute window. A topic doubling in signal count every 15 minutes scores high velocity; a topic with constant signal count scores near-zero velocity.

---

## 12. Audience Segmentation and Golden Records

**Audience segmentation** is the practice of dividing a potential customer population into subgroups whose members share relevant characteristics, and directing different marketing messages or bids toward different subgroups. Traditional segmentation uses demographic data (age, location, job title), behavioral data (search history, purchase history), or firmographic data (company size, industry) as the basis for grouping.

This system adds a fourth segmentation basis: **topic activation**. Rather than asking "who is this person?" (demographic) or "what have they done?" (behavioral), it asks "what topic area is attracting audience attention right now?" The resulting segments are not defined by individual user attributes; they are defined by collective market attention.

A **Golden Record** is the system's term for one of these activated segments. The term comes from data management, where a "golden record" is the single, authoritative, deduplicated version of an entity (a customer, a product, an account) after merging duplicate records from multiple sources. The system repurposes this concept to mean: the single, authoritative, deduplicated representation of a market moment — a snapshot of which topic is generating enough pressure to warrant an advertising response, at this specific time.

Each Golden Record contains:

- **Topic cluster:** The theme that is generating pressure (e.g., "ai-chips")
- **MPI score:** The pressure level at the time the record was created (e.g., 0.87)
- **Signal count:** The number of independent signals that contributed (e.g., 42)
- **Audience proxy:** A set of targeting parameters describing the characteristics of the audience most likely to be engaging with this topic (see Section 14)
- **Recommended action:** A text description of the suggested campaign response, generated based on the cluster's MPI score and urgency
- **Expiry:** A timestamp between one and eight hours from creation, after which the record is no longer active

The expiry depends on velocity: eight hours for a slow-moving topic, down to one hour for the fastest. It reflects the transient nature of market pressure, on the assumption that what rises quickly also fades quickly; that assumption has not been tested yet. A topic cluster generating MPI 0.87 at 10:00 AM may have cooled to MPI 0.45 by 18:00, as the news cycle moves on. Automatically expiring Golden Records forces the system to revalidate that the topic is still generating pressure before any long-running campaign continues to draw budget against it.

---

## 13. Programmatic Advertising and Bid Adjustment

**Programmatic advertising** is the automated buying and selling of digital advertising inventory through auction-based systems, without direct human negotiation between buyers and sellers. An advertiser specifies a target audience, a maximum bid, and a creative asset. When a user matching the target audience visits a page that carries advertising, an auction is conducted in real time (typically within 100 milliseconds), and the highest qualifying bid wins the right to display the ad to that user.

**Real-Time Bidding (RTB)** is the dominant mechanism within programmatic advertising. The auction for each ad impression happens at the moment the impression is available — not in advance. An advertiser who raises their maximum bid for a keyword category at 10:05 AM will benefit from that higher bid on all impressions auctioned from that moment forward.

**Bid adjustment** is the act of modifying the maximum bid for a keyword category, audience segment, or placement. Bid adjustments are expressed as percentage changes: a +25% bid adjustment means the advertiser is willing to pay up to 25% more per click than their base bid for impressions that match the defined conditions.

The system's playbook engine can execute bid adjustments automatically via the Google Ads API when a Golden Record is created. If an operator configures a playbook that says "when 'ai-chips' MPI exceeds 0.75, increase bids by 20% on campaign ID 123456," the system will call the Google Ads API with that instruction within five minutes of the condition being met.

The rationale is straightforward: when market pressure around a topic is high, the audience actively engaging with that topic is likely in a state of heightened receptivity to relevant advertising. A higher bid secures more impressions with that audience while the window is open. When pressure subsides and the Golden Record expires, the bid adjustment can be reversed, returning the campaign to its baseline cost structure.

---

## 14. The Audience Proxy

An **audience proxy** is a set of targeting parameters used to approximate a target audience when individual-level behavioral data is not available or not sufficient. Rather than targeting by individual user profiles, an audience proxy defines the characteristics of a context or moment that is likely to attract the right audience.

Each Golden Record carries an audience proxy with three components:

**Sources:** Which data platforms contributed the most signals to this cluster's current pressure. If 60% of signals came from LinkedIn and 30% from news sources, this indicates a professional audience is driving the discussion — suggesting that LinkedIn-targeted advertising and B2B-positioned messaging will be more relevant than consumer-oriented channels.

**Topic tags:** The primary topic cluster name, used as a keyword targeting signal on ad platforms. Advertising against "ai-chips" as a topic signal reaches users currently reading content about that topic, aligning ad delivery with active audience attention.

**Urgency level:** The urgency classification of the signals contributing to this cluster. A "high" urgency cluster suggests breaking news dynamics — the audience may be time-constrained and looking for immediate solutions, which affects the tone and call-to-action of relevant ad copy.

The audience proxy describes a market environment and is not a list of customers. It can, however, contain personal data: when posts from X contribute to a topic, the Golden Record lists the names of the accounts that wrote them. See Section 26 for the personal data the system stores.

---

## 15. Playbooks — Predetermined Automated Responses

A **playbook** in marketing operations is a documented set of actions taken in response to defined conditions. The term originates in sports, where a playbook contains the set of plays (predefined formations and movements) that a team executes in response to specific game situations.

In marketing, a playbook defines: if condition X occurs, execute actions A, B, and C.

This system implements playbooks as machine-executable configurations stored in a JSON file. When a Golden Record is created, the playbook engine checks all active playbooks for conditions that match the record's characteristics. If a match is found, the action chain executes automatically.

**Trigger conditions:**
- **Topic cluster pattern:** The cluster name, which can include glob wildcards. A pattern of `"ai-*"` matches both "ai-chips" and any future cluster whose name begins with "ai-"
- **Minimum MPI:** The pressure threshold that must be exceeded before the playbook fires
- **Urgency levels:** A list of acceptable urgency levels (e.g., only fire for "high" urgency clusters)
- **Cooldown period:** The minimum time between successive executions of the same playbook for the same cluster, preventing repeated actions while the same cluster remains above threshold

**Action types:**

**Bid adjustment:** Calls the Google Ads API or Meta API to modify bids on specified campaigns. The action specifies which campaigns to adjust, by what percentage, and in which direction. This action is reversible — a companion playbook can define conditions under which the bid adjustment is unwound.

**Content brief:** Posts a structured document to a webhook URL. A content brief outlines the topic, the detected signals, the audience characteristics, and recommended messaging angles for the marketing team's content creators. This action does not create advertising copy; it creates a structured briefing document that a copywriter or content team member uses as a starting point.

**Slack escalation:** Posts a formatted message to a Slack channel via webhook. This action is used when a situation requires human judgment before automated actions proceed — for example, when a competitor makes a major announcement that requires a response, but the appropriate response depends on context that the playbook cannot evaluate.

**Playbook testing (dry-run mode):**  
Before activating a playbook in production, an operator can test it using the API's test endpoint. The playbook executes against a synthetic Golden Record without calling any external APIs (Google Ads, Meta, Slack). The simulated actions and their parameters are logged to the database with a `dry_run` flag, allowing the operator to verify that the conditions, action parameters, and API calls are correctly configured before any real campaign spend is affected.

---

## 16. Alert Rules — Human Notification Layer

Not all market developments are appropriate for automated response. A competitor filing for bankruptcy, a major regulatory ruling, or an executive departure may generate significant market signals but require human judgment before any advertising response is appropriate. Alert rules address this case: they notify a human when defined conditions are met, without triggering automatic action.

Alert rules are configurable by topic cluster (with glob pattern matching), minimum MPI threshold, and minimum signal count. When a Golden Record matches a rule's conditions, the system dispatches a notification through one or more channels:

**Slack:** A formatted message is posted to a specified Slack channel via webhook URL. This is appropriate for team-wide awareness of significant market movements.

**Generic webhook:** An HTTP POST request is sent to a configured URL with the Golden Record details in the request body. This integrates with any system that can receive webhook payloads — project management tools, custom dashboards, CRM platforms.

**Email (SMTP):** A notification email is sent to configured recipients. This channel is appropriate for distributing alerts to stakeholders who do not use Slack or custom integrations.

**Suppression interval:**  
Each alert rule carries a configurable suppression interval, measured in minutes. If a topic cluster remains above the MPI threshold for multiple consecutive detection cycles (every five minutes), the system would, without suppression, send a new alert on every cycle. For a cluster at MPI 0.82 for six consecutive cycles, this would produce six Slack messages in 30 minutes for the same topic, which creates alert fatigue.

**Alert fatigue** is the desensitization of recipients to notifications when too many notifications arrive in quick succession. A recipient who receives 30 alerts per day will begin to ignore them, defeating the purpose of the alert system. The suppression interval prevents repeated notifications for a sustained condition, sending one alert when the condition is first detected and then suppressing further alerts until either the suppression period expires or the MPI drops below threshold and re-crosses it.

---

## 17. The Full Data Flow (Business View)

The following describes, without technical detail, what happens from the moment a relevant article is published to the moment a campaign bid is adjusted.

**Step 1 — Signal ingestion**  
Six data connectors (news API, LinkedIn, Reddit API, Twitter API, RSS parsers, web scrapers) continuously collect published text. Each item is tagged with its source and collection timestamp and placed into an incoming queue.

**Step 2 — Semantic enrichment**  
Every five minutes, a batch of collected items (up to 100) is classified by the language model, one item at a time. Each item is assigned a category (opportunity, threat, or noise), a sentiment (positive, negative, or neutral), an urgency level (high, medium, or low), and a confidence score. Items classified as noise are excluded from further processing but retained for audit purposes.

**Step 3 — MPI computation**  
The classified signals are aggregated by topic cluster and time bucket. For each cluster, the volume, velocity, and sentiment components are computed and combined into a single MPI score. Scores below 0.72 are recorded but do not trigger actions. Scores at or above 0.72 proceed to Step 4.

**Step 4 — Golden Record creation**  
For each cluster that has crossed the 0.72 threshold, the system creates a Golden Record: a structured object containing the MPI score, signal count, audience proxy, recommended action text, and an expiry timestamp between one and eight hours away, depending on velocity. The Golden Record is stored in the database and visible on the dashboard's segment sidebar.

**Step 5 — Playbook evaluation**  
The playbook engine checks each active playbook against the new Golden Record. For each matching playbook, the cooldown period is checked. If the playbook has not fired recently for this cluster, the action chain executes: bid adjustments are submitted to ad platforms, content briefs are posted to webhooks, and Slack escalations are sent.

**Step 6 — Alert dispatch**  
Separately from playbooks, the alert rule engine checks each active rule against the new Golden Record. Rules that match and are not within their suppression interval dispatch notifications to configured channels.

**Step 7 — Audience sync**  
If an ad platform integration is active (Google Ads and/or Meta), the Golden Record's audience proxy is synchronized to the platform as an audience definition. This creates a targetable audience in the platform that corresponds to users currently engaging with the cluster's topic.

**Step 8 — Performance collection**  
24 hours after a Golden Record is created and its associated campaigns have been running, the system collects CTR and conversion data from the ad platforms. This data is stored as performance events linked to the Golden Record.

**Step 9 — Weekly calibration**  
Every Monday at 09:00 UTC, the calibration engine analyzes 30 days of performance events. It computes per-cluster hit rates, evaluates whether the current 0.72 threshold is economically optimal, and proposes revised weights if source weight changes would improve hit rates. A human reviewer approves or rejects these proposals before they take effect.

---

## 18. Performance Measurement and Attribution

**Click-Through Rate (CTR)** is the ratio of users who clicked on an advertisement to the total number of users who saw it. A CTR of 1.5% means that for every 1,000 impressions (ad displays), 15 users clicked. CTR is a direct indicator of ad relevance: a high CTR means the ad is resonating with the audience it was shown to; a low CTR means the audience was not responsive.

This system uses 1.5% CTR as the minimum acceptable performance threshold. Campaigns associated with Golden Records that achieved CTR ≥ 1.5% are classified as hits. Those that fell below are classified as misses.

**Why CTR and not conversion rate or revenue?**  
Conversion tracking (measuring actual sales or sign-ups resulting from an ad click) requires integration with e-commerce or CRM systems that vary by advertiser. CTR is a platform-native metric available for any campaign on Google Ads or Meta, regardless of the advertiser's backend. The system uses CTR as the primary metric because it is universally available and directly measures the quality of the audience-topic alignment — which is what this system attempts to optimize.

**Attribution** refers to the process of assigning credit for a conversion to the specific touchpoints that preceded it. Attribution is a complex and contested subject in digital advertising; a user may see an ad, not click, later search for the product, and convert via a different channel. This system does not attempt to model multi-touch attribution. It uses last-click attribution at the ad platform level (standard for Google Ads and Meta) because it is the most straightforward measure available and sufficient for evaluating whether a topic-driven campaign outperforms baseline.

**Hit rate:** The proportion of Golden Records that produced campaigns achieving CTR ≥ 1.5%. A hit rate of 67% means two-thirds of activated audience segments performed above the minimum acceptable threshold. This metric is computed per topic cluster, allowing the business to identify which clusters consistently produce high-performing campaigns and which clusters produce lower-quality audience activation.

**Precision and recall:**  
The calibration engine reports precision and recall in addition to hit rate. These terms come from statistics and information retrieval:

- **Precision:** Of all the times the system activated a campaign, what fraction were warranted (produced a hit)? Low precision means the system is triggering too often — activating campaigns for signals that do not produce results.

- **Recall:** Of all the market trends that occurred and could have been exploited, what fraction did the system detect and act on? Low recall means the system is missing opportunities — trends that passed without a corresponding campaign activation.

A system with high precision and low recall is conservative — it acts infrequently but is usually right. A system with low precision and high recall is aggressive — it acts frequently but wastes budget on misses. The calibration engine proposes threshold adjustments to move toward the point that maximizes the hit rate given the business's tolerance for wasted spend versus missed opportunities.

---

## 19. The Feedback Loop and Calibration

A **feedback loop** in a business context is a process by which the outputs of a system are used to adjust the inputs of that same system. Without a feedback loop, a system operates on fixed parameters regardless of whether those parameters are producing good outcomes.

This system implements a weekly feedback loop:

1. Campaigns are activated based on the current MPI threshold (0.72) and source weights
2. Performance data (CTR, conversions) is collected 24 hours after activation
3. The calibration engine analyzes 30 days of performance data to evaluate whether the current threshold and weights are producing optimal hit rates
4. The calibration engine proposes specific adjustments: a revised MPI threshold and revised source weights
5. A human reviewer approves or rejects the proposal
6. If approved, the new weights take effect on the next computation cycle (within five minutes)

**Why human approval, not automatic adjustment:**  
Automatic adjustment creates the risk of feedback loops becoming self-reinforcing in ways that are contextually inappropriate. If the system observes that campaigns triggered at MPI 0.72 underperform campaigns triggered at MPI 0.85 during a week dominated by an unusual market event (a major acquisition announcement, a regulatory ruling), it might propose raising the threshold to 0.85. This would be appropriate for the unusual week but would cause the system to miss many normal-week opportunities that were perfectly adequate at 0.72.

Human approval ensures that proposed changes are reviewed in the context of broader market conditions. A reviewer who recalls that the previous month was dominated by an anomalous event can reject the proposal and note the reason. The system records all proposals, approved or rejected, for historical reference.

**Minimum sample requirement:**  
The calibration engine requires at least 30 measured outcomes (Golden Records with associated performance data) before generating a proposal. Below this threshold, the sample size is insufficient to distinguish a genuine performance pattern from random variation. Generating a proposal based on five data points would produce statistically unreliable recommendations.

---

## 20. Share of Voice and First-Mover Positioning

**Share of voice** is the proportion of total advertising exposure within a category that belongs to a specific advertiser, measured relative to the total advertising activity in that category. An advertiser with 40% share of voice in the "cloud computing" keyword category captures 40% of the impressions available to advertisers bidding on that category.

Share of voice is relevant to this system in the following way: in real-time bidding markets, share of voice in an emerging topic category is initially unclaimed. Before competing advertisers recognize and bid on the category, any bidder who enters the category early captures a disproportionate share of available impressions at below-equilibrium rates.

This is the economic logic of trend arbitrage. The market for advertising against a specific topic is initially illiquid — few buyers, depressed prices. Early entry captures inventory cheaply. As more buyers recognize the trend, competition increases, prices rise, and share of voice becomes more expensive to maintain.

**First-mover positioning** refers to the strategic advantage of being the first entrant in a new category or opportunity. In advertising, first movers establish brand associations with a topic before competitors, at lower cost per impression. This is particularly valuable in fast-moving market segments (AI technology, emerging regulatory categories) where audience attention coalesces around specific topics quickly and then disperses as the news cycle moves on.

The system is designed to operationalize first-mover positioning not as a one-time event but as a repeating process — capturing early entry across multiple topic cycles rather than a single opportunity.

---

## 21. What the Dashboard Shows and Why

The dashboard presents six categories of information to the person operating the system.

**Real-time heatmap:**  
A grid showing MPI intensity per topic cluster (columns) over 5-minute time buckets in the last 60 minutes (rows). Cells are color-coded by MPI score. This visualization answers the question: which topics are generating pressure right now, and when did that pressure start? A cluster with high MPI scores in recent time buckets but low scores in earlier buckets indicates a sudden spike — a trend arbitrage candidate. A cluster with uniformly high scores across all time buckets indicates a sustained discussion — an established story rather than an emerging one.

**Active segments sidebar:**  
A list of current Golden Records ordered by MPI score. Each card shows the topic cluster, the MPI score, the signal count, the recommended action, and the time remaining before the record expires. This is the operational feed for a marketer who wants to know: what should we be acting on right now?

**KPI summary row:**  
Four headline numbers: total signals in the current window, number of active topic clusters generating signals, peak MPI score across all clusters, and number of active Golden Records. These provide a rapid orientation to system activity without requiring the operator to read the full heatmap.

**Per-cluster MPI gauges:**  
A set of gauge dials showing the current peak MPI score for each cluster. This provides a compact summary of relative pressure across all clusters at a glance.

**Performance panel:**  
A summary of campaign performance metrics for recently expired Golden Records, including per-cluster hit rates and CTR distributions. This is the operational performance review layer, allowing an operator to identify which clusters are consistently producing above-threshold campaigns and which are falling short.

**Signal configuration page:**  
An interface for defining, editing, and deleting the topic clusters that the system monitors. Changes made here determine which topics the system tracks and what synthetic data is generated in demo mode. This page is designed for marketing operations teams who need to adjust cluster definitions without accessing the database directly.

---

## 22. Configuring the System for a Specific Business

Out of the box, the system monitors five topic clusters in the AI technology sector. These defaults demonstrate the system's capabilities but are not likely to match the specific needs of a business operating in a different sector.

The cluster configuration system allows a business to replace the defaults with clusters relevant to their market. A financial services firm might monitor clusters such as "interest rate policy," "crypto regulation," and "fintech funding activity." A consumer goods company might monitor "supply chain disruption," "retail channel shifts," and "brand sentiment spikes." A pharmaceutical company might monitor "clinical trial results," "FDA approvals," and "drug pricing legislation."

For each cluster, the operator configures:
- **A unique name** (used as the identifier in the database and in ad platform configurations)
- **A display name** (shown in the dashboard)
- **Source distribution** (which of the six data sources should be monitored for this cluster)
- **Urgency level** (how time-sensitive signals in this cluster typically are)
- **Signal count target** (how many signals to include in a demo seed run for this cluster)
- **MPI target** (the demo MPI score for this cluster — this is for demonstration only; the production MPI is computed from real signals)
- **Positive sentiment bias** (the expected proportion of positive signals, used in demo data generation)
- **Sample signal texts** (example texts used to populate demo seeds with realistic-looking content)

The MPI threshold (0.72) and source weights (`config/source_weights.json`) are global parameters that apply across all clusters. Cluster-specific threshold tuning is not currently supported; all clusters use the same activation threshold.

---

## 23. Operational Requirements

**What the system requires to run:**

**Infrastructure (automated via Docker Compose):**
- A machine with Docker installed and at least 8GB of RAM available for containers
- Outbound internet access for data source and ad platform API calls
- [Ollama](https://ollama.com) with the default local models, and a graphics card able to run them (developed on one with 8GB of memory)
- Sufficient disk space for Kafka log retention (168 hours, volume scales with signal ingestion rate)

**External service credentials (configured via `.env` file):**
- Anthropic API key (optional, required only to use Claude instead of the local models)
- Google Ads API credentials (optional, required only for bid adjustment integration)
- Meta Ads API credentials (optional, required only for Meta campaign integration)
- Data source credentials as needed (Reddit API, Twitter API, NewsAPI, LinkedIn API)
- Email SMTP credentials (optional, required only for email alert channel)

**Human involvement:**
- Initial configuration of topic clusters, alert rules, and playbooks
- Weekly review of calibration proposals (approval or rejection)
- Periodic review of active playbooks as market conditions evolve
- Monitoring of dashboard for situational awareness

**What the system does not require after configuration:**
- Human involvement in signal ingestion
- Human involvement in MPI computation
- Human involvement in Golden Record creation
- Human involvement in playbook execution (for pre-approved playbooks)
- Human involvement in performance data collection

---

## 24. Costs and Cost Drivers

The system's variable operating costs are dominated by two categories: data source access and advertising spend.

**LLM inference cost:**  
With the default local models there is no fee per call; the cost is the hardware and its electricity. Speed is the limit instead: in a small test, the classifier handled about 1,800 signals per hour. If the system is configured to use Claude, every signal becomes a paid API call, and operators should review Anthropic's current pricing and monitor usage through the Anthropic console.

**Advertising spend:**  
Bid adjustments executed by the playbook engine increase the bids on configured campaigns. The magnitude of spend impact depends on the configured bid adjustment percentage and the base campaign budget. An operator should configure bid adjustment limits in their Google Ads and Meta campaigns to prevent the system from adjusting bids beyond intended ranges.

**Infrastructure cost:**  
All infrastructure runs in Docker containers. Cloud deployment costs depend on the provider and instance size. Minimum specifications for stable operation are approximately 4 vCPUs and 8GB RAM; higher ingestion volumes require more resources.

**Data source costs:**  
Most data source APIs have free tiers sufficient for testing but impose per-request costs at production ingestion volumes. The Reddit API, Twitter API, LinkedIn API, and commercial news APIs each have their own pricing tiers.

---

## 25. Limitations and What This System Does Not Do

**This system does not predict the future:**  
MPI measures what is currently happening in public discourse, not what will happen next. A high MPI score on "ai-chips" means many sources are currently discussing AI chip supply constraints — it does not mean that supply constraints will worsen, or that the market will respond in any particular way.

**This system does not identify individual consumers:**  
The system measures topics. It does not build profiles of individuals or try to link an account to a real person. It does store personal data that appears in public posts, as described in Section 26.

**This system does not create advertising creative:**  
Playbooks generate content briefs (structured descriptions of the topic, audience, and recommended messaging angles), but they do not write ad copy or design visual assets. Those remain human-authored.

**This system does not guarantee campaign performance:**  
The 0.72 MPI threshold is an initial setting, not evidence of performance: no campaign has been run with this system. Campaigns may underperform even when activated against a high-MPI Golden Record, because ad performance depends on many factors beyond topic relevance (creative quality, bidding competition, landing page experience, audience fatigue).

**This system does not replace a media strategy:**  
The system identifies when to act and where to direct advertising resources. It does not determine the overall media mix, the brand positioning, the budget allocation across channels, or the long-term campaign strategy. These remain decisions for a marketing leadership team.

**Language coverage is limited:**  
The classifier has been tried only on a small set of English and Spanish examples written for testing. Accuracy on real posts, and in other languages, has not been measured.

**This system does not model competitive response:**  
The system detects trends in public discourse but does not observe competitor advertising activity, bid prices, or campaign targeting. The trend arbitrage window is estimated based on typical market dynamics; the actual window in a specific market depends on competitive dynamics that are not directly observable.

---

## 26. Risk Considerations

**Personal data:**  
The database stores the text, the link and the author's account name of each collected post, and Golden Records can list X account names. Those account names are not sent to ad platforms or included in content briefs. Posts can also mention other people. This information is public, but privacy laws and each platform's terms still apply to it. With the default local models, post text is not sent to an external AI service; if Claude is configured, it is. The system has no automatic deletion of old posts and no process for handling a person's request to delete their data. Both should be defined before collecting real data at scale.

**Data source reliability:**  
The system's signal quality depends on the quality and availability of the data sources it consumes. API outages, rate limiting, or changes to a platform's API terms of service can reduce signal volume for affected sources. The MPI calculation is designed to degrade gracefully — fewer signals produce lower MPI scores rather than erroneous scores, which has the conservative effect of reducing campaign activation rather than producing false positives.

**LLM classification accuracy:**  
The language model assigns categories and sentiments based on the meaning of the text. Occasional misclassification is unavoidable. The confidence score attached to each classification provides a quality signal; operators can configure the system to exclude low-confidence signals from MPI computation if misclassification is a concern. The LLM does not have access to context beyond the text of the individual signal and its recent context window.

**Threshold validity:**  
The 0.72 MPI threshold has not been calibrated against real performance data. Once campaigns produce results, the weekly calibration cycle can propose corrections, both now and later if market conditions change. Until then, alerts should be treated as suggestions to review.

**Automated campaign modifications:**  
Playbooks that execute bid adjustments via the Google Ads or Meta APIs modify live campaign budgets and bidding strategies. An incorrectly configured playbook could apply large bid adjustments to high-spend campaigns. Operators should:
1. Test all playbooks in dry-run mode before activating them
2. Configure maximum bid adjustment limits within the ad platforms themselves (not just in the playbook)
3. Review playbook execution logs regularly during the initial deployment period
4. Start with conservative bid adjustment percentages and increase them after validating performance

**Platform API dependencies:**  
The bid adjustment and audience sync features depend on the Google Ads API and Meta API remaining available and maintaining their current interfaces. API deprecations or authentication requirement changes can interrupt automated actions. The system logs API failures to the `audience_sync_log` table and continues operating without aborting the pipeline; failures are visible in the platform monitoring section of the dashboard.

---

## 27. Glossary of Marketing and Business Terms

**Attribution**  
The process of assigning credit for a business outcome (sale, sign-up, click) to the specific marketing touchpoints that preceded it. Last-click attribution assigns full credit to the final touchpoint before conversion.

**Audience Proxy**  
A set of targeting parameters used to approximate a target audience based on contextual signals rather than individual user profiles.

**Audience Segmentation**  
The practice of dividing a potential customer population into subgroups whose members share relevant characteristics, enabling differentiated marketing approaches toward each subgroup.

**Audience Sync**  
The process of pushing an audience definition from this system to an ad platform (Google Ads, Meta), where it becomes a targetable audience for campaign activation.

**Bid Adjustment**  
A percentage-based modification to the maximum amount an advertiser is willing to pay per click or impression in an auction, applied in response to specific conditions (audience match, topic, time of day).

**Calibration**  
The process of adjusting system parameters (thresholds, weights) based on observed performance data, with the goal of improving future outcomes.

**Content Brief**  
A structured document outlining the requirements, audience, tone, and key points for a piece of marketing content, created as a starting point for a copywriter or content team.

**CTR (Click-Through Rate)**  
The ratio of users who clicked on an advertisement to the total number of users who saw it. A CTR of 1.5% means 15 clicks per 1,000 impressions.

**First-Mover Advantage**  
The competitive benefit accruing to the first entrant in a new market or opportunity, including lower acquisition costs and established audience associations before competition increases.

**Feedback Loop**  
A process by which the outputs of a system are used to adjust the inputs of that system, allowing it to improve performance over time based on observed results.

**Golden Record**  
In this system: an actionable audience segment created when a topic cluster's MPI score exceeds the activation threshold. Expires one to eight hours after creation, depending on velocity, and includes the audience proxy, MPI score, signal count, and recommended action.

**Hit Rate**  
The proportion of activated audience segments (Golden Records) that produced campaigns achieving the minimum acceptable CTR threshold (1.5%). A hit rate of 67% means two-thirds of activations met the performance benchmark.

**Intent Signal**  
Observable data indicating a consumer's or market's interest in or likelihood of taking a specific action. This system processes market-level intent signals derived from aggregate public discourse.

**MPI (Market Pressure Index)**  
This system's proprietary composite score (0.0–1.0) measuring the aggregate attention and momentum a topic cluster is generating, computed from weighted signal volume, velocity and sentiment.

**Noise**  
In signal processing and data analysis: the portion of a data stream that does not contain meaningful information. In this system, signals classified as "noise" are published text that does not constitute a meaningful business signal despite mentioning a monitored topic.

**Playbook**  
A predetermined set of actions configured to execute automatically when defined conditions are met, without requiring real-time human decision-making.

**Precision**  
The proportion of system activations that were warranted — of all campaigns the system triggered, what fraction produced a positive outcome.

**Programmatic Advertising**  
The automated buying and selling of digital advertising inventory through real-time auction systems, without direct negotiation between buyers and sellers.

**Recall**  
The proportion of genuine opportunities that the system detected — of all trends that could have been exploited, what fraction did the system identify and act on.

**Real-Time Bidding (RTB)**  
A mechanism within programmatic advertising in which the auction for each individual ad impression occurs in real time at the moment the impression becomes available.

**Share of Voice**  
The proportion of total advertising exposure in a category that belongs to a specific advertiser, relative to the total advertising activity in that category across all advertisers.

**Signal**  
Any piece of published text that provides evidence of attention, activity, or sentiment around a monitored topic. This system processes signals from news publications, LinkedIn, Reddit, Twitter, RSS feeds, and web scrapers.

**Signal-to-Noise Ratio**  
The proportion of a data stream that contains meaningful information relative to the proportion that is irrelevant or random. A higher signal-to-noise ratio indicates more actionable data relative to noise.

**Suppression Interval**  
A configured time window during which repeated notifications for the same condition are blocked, preventing alert fatigue.

**Topic Cluster**  
A defined area of market discourse that the system tracks as a unit. All signals related to a cluster are aggregated together when computing MPI scores.

**Trend Arbitrage**  
The practice of acting on a market trend before it is widely recognized by competing advertisers, capturing a window of lower-cost advertising inventory before competition for the relevant audience intensifies.

**Velocity**  
The rate of change in signal volume over time. A topic whose signal count is accelerating has high velocity; a topic with stable signal count has low velocity.

**Zero-Day Response**  
The operational goal of executing a campaign response on the same calendar day that a triggering market event occurs, contrasted with standard planning cycles that may delay response by days or weeks.

---

*This document describes the system as built. The 0.72 MPI threshold, the 1.5% CTR benchmark, the one-to-eight-hour Golden Record lifetime and the weekly calibration schedule are configured values. They have not been validated with real campaigns.*
