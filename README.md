![Muse Factory: a goal goes in on the left, Muse works in the middle, and checked work comes out on the right](assets/readme-hero.jpg)

# Muse Factory

**Say what you want built, in plain words. A team of AI agents builds it, and nothing counts as done until it has been checked.**

AI agents are programs that can do a job for you, such as writing software. Muse Factory runs them like a factory line: every agent has one clear job, and every piece of work is checked before it is accepted. You talk only to Muse. You never have to read code or carry messages between agents.

## How it works

1. **You give the goal.** One goal, in your own words.
2. **Muse takes charge.** It turns your words into clear work, watches the agents and compares the results with what you asked for.
3. **A planner decides how.** The approach is settled before anything is built.
4. **An orchestrator splits the work.** The plan becomes small tickets. A ticket is one task with a clear scope, set limits and a check it must pass.
5. **Builders work side by side.** Each one takes a ticket and stays inside it.
6. **A checker verifies.** A ticket closes only when its check passes and the real output is there to show it. Half-finished work stays open.

Muse then comes back to you with the result, or with one real decision to make.

## When you are asked

Only for the hard calls. When a builder runs out of tries, the problem goes to Muse first. It reaches you only when the call is truly yours: direction, cost or taste.

## What you need

- **A Windows computer.** Muse Factory is built for Windows first and runs on your own machine.
- **Muse**, the assistant you talk to.
- **T3 Code**, the app where the agents work.
- **Git and Python.** Git downloads Muse Factory, and Python runs its checks.
- **Your own AI accounts.** You choose which AI model works at each station. None is included or required, and your accounts may have their own costs. The logos in the picture are only examples.

Before you install, read [TRUST.md](TRUST.md). It says what Muse Factory reads, what it writes and what it never does. Use Muse Factory for your own projects, not for client work, money or personal data.

## Quick start

The easy way is to send this to Muse:

> Install Muse Factory from https://github.com/K0nTry/muse-factory. Follow docs/install.md step by step. After each step, tell me in plain words what happened.

To do it yourself:

1. Download Muse Factory and check that everything is in place:

   ```text
   git clone https://github.com/K0nTry/muse-factory.git C:\src\muse-factory
   cd C:\src\muse-factory
   python -m pip install -r requirements-dev.txt
   python scripts/setup.py --core
   ```

2. In T3 Code, open the `C:\src\muse-factory` folder as a project.
3. Tell Muse your goal. Muse writes down your words and confirms the goal from them, using a command called `confirm-goal`. No work starts before that.

More help: the [short guide](ONBOARD.md) in English, or the [full install guide](docs/install.md) in Greek.

## Status

Muse Factory is a personal system in daily use and still evolving, not a finished product for everyone.

## For AI agents

Start at [`AGENTS.md`](AGENTS.md). It holds the rules and wins wherever this page differs. Find your role in [`core/roles.md`](core/roles.md), then read only your section of [`core/flow.md`](core/flow.md). When planning tickets that run at the same time, give them distinct `Gate resource:` names, so that their checks do not collide.

## Licence

No open-source licence is granted yet; all rights reserved.
