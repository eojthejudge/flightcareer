If I were designing a self-hosted multiplayer career system for MSFS, I'd deliberately avoid any dependency on MSFS Career Mode and treat the simulator as a flight engine.

Goals

Must support:

Single-player
Multiplayer companies
Shared fleets
Self-hosted deployment
Dedicated server on Linux
MSFS 2024 and potentially X-Plane integration later
No subscription costs
Mod-friendly mission generation

Given your homelab and Linux experience, I'd design it as a set of services.

High-Level Architecture
                     Internet/LAN
                           |
                +-------------------+
                | Reverse Proxy     |
                | Nginx/Traefik     |
                +-------------------+
                           |
         +-----------------+-----------------+
         |                                   |
         v                                   v

+----------------+              +----------------+
| Web Frontend   |              | REST API       |
| React/Next.js  |              | FastAPI        |
+----------------+              +----------------+
                                         |
                   +---------------------+---------------------+
                   |                     |                     |
                   v                     v                     v

          +--------------+    +----------------+    +----------------+
          | PostgreSQL   |    | Redis          |    | MinIO          |
          | Career DB    |    | Event Queue    |    | Screenshots    |
          +--------------+    +----------------+    +----------------+
                                         ^
                                         |
                           +-------------+-------------+
                           |
                    Flight Telemetry
                           |
                 +---------+----------+
                 | SimConnect Client |
                 +-------------------+

Components
1. Backend API

FastAPI (Python)

Reasons:

Fast development
Excellent OpenAPI support
Async
SQLAlchemy
Easy Docker deployment

Provides:

/auth
/companies
/fleets
/aircraft
/missions
/pilots
/finances
/flights
/maintenance

2. Database
PostgreSQL

Everything persistent lives here.

Tables:

companies
users
pilots
aircraft
missions
flight_logs
maintenance
airports
economy
fuel_prices

3. Telemetry Client

Installed on every player PC.

Written in:

Python
or
.NET 8

Responsibilities

Using SimConnect:

Position
Altitude
Fuel
Aircraft type
Engine state
Speed
Departure
Arrival


Uploads data every few seconds.

{
  "pilot":"toni",
  "aircraft":"N123AB",
  "lat":47.1,
  "lon":8.4,
  "fuel":72
}

Company System

A company can contain:

Company
 ├─ Aircraft
 ├─ Employees
 ├─ Bases
 ├─ Cash
 └─ Reputation


Example:

Alpine Charter AG


Owned by:

Toni
Mike
Sarah


Shared company bank account.

Aircraft Ownership

Aircraft are physical assets.

Example:

C172 HB-TON


Located:

LSZB


If another player wants to fly it:

aircraft must be available
aircraft must be at same airport

This makes fleet logistics meaningful.

Mission Generator

Most important component.

Mission Types
Passenger
LSZB -> LSZA

4 passengers
CHF 1,350 reward

Cargo
LSGS -> LSGK

220kg medical supplies
CHF 2,200 reward

Ferry
Move company aircraft

SAR
Search square
Target coordinates

Bush Flying

Generated using runway sizes.

Mission Generation Logic

Use airport data:

Sources:

Navigraph
Little Navmap database
OurAirports

Store locally.

Generate jobs:

Population
Runway length
Distance
Economy factor


Example:

Bern
 ->
Saanen

Passenger demand score


Creates charter job.

Economy Model

Simple at first.

Income
Flights
Contracts
Bonuses

Expenses
Fuel
Maintenance
Insurance
Pilot salaries
Aircraft payments


Daily cron jobs execute:

Lease payments
Hangar fees
Insurance

Maintenance Model

Every aircraft accumulates wear.

Example:

Engine wear
Landing gear wear
Airframe wear


Hard landing:

> 500 fpm

extra damage


Overstress:

+4g


Damage event.

Multiplayer Features

This is where I think your original idea gets interesting.

Shared Missions

Mission assigned to:

Cargo Contract #812


Participants:

Pilot A
Pilot B
Pilot C


Example:

Cessna Caravan transports cargo
Fighter escort event
Bush trip convoy

Reward divided automatically.

Live Operations Map

Using Leaflet:

Map
 ├─ Aircraft
 ├─ Bases
 ├─ Missions
 └─ Friends


Like FlightRadar24 for your company.

Discord Integration

Very useful.

Events:

Toni departed LSZB

Cargo delivered
+ CHF 12,500

Aircraft damaged


Could become the primary UI for small groups.

Anti-Cheat

Keep it lightweight.

Track:

Sim rate
Pause usage
Teleport
Fuel additions
Position jumps


Flag suspicious flights.

Not necessarily reject them.

Future Extensions
AI Dispatcher

A local LLM could:

Generate contracts
Generate pilot briefs
Generate company news
Generate emergencies


Your local AI interests make this a natural fit.

Dynamic Economy

Regional demand:

Food
Medicine
Passengers
Fuel


Supply and demand move with completed flights.

Minimum Viable Product

For a one-person project, I'd build only:

Phase 1 (1-2 months)
FastAPI
PostgreSQL
React frontend
SimConnect client
Users
Companies
Missions
Flight validation
Phase 2 (2-4 months)
Shared aircraft ownership
Fleet positioning
Maintenance
Discord integration
Phase 3
Multiplayer missions
Economy simulation
Dynamic world

The key design decision is: never depend on internal MSFS Career Mode data. Build your own career world entirely in PostgreSQL, and use SimConnect only to verify what happened in the simulator. That approach survives simulator updates, allows self-hosting on your Rocky Linux or future Proxmox homelab server, and makes multiplayer a first-class feature instead of trying to bolt it onto Asobo's single-player career system.