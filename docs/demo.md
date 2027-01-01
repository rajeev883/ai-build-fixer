# Demo video

[The demo video](https://www.youtube.com/watch?v=KDb7gyJpxh4) is a screen recording of a real run on 2 January 2027: a build fails, and the agent opens a pull request. This page was the plan for it, and it helps to record a new one. The finished video has captions instead of a voice.

[The AWS video](https://www.youtube.com/watch?v=NJSlPycyvhw) shows the same agent on a small AWS server, on the same day.

[The first video](https://www.youtube.com/watch?v=EonyAUcP8JY) is older. It was made from the saved results of another run.

> **When:** on a day without an evaluation round. The demo uses about 5 of the 100 free Groq requests of a day, and the worker must be off during a round.

## Prepare

1. **Try everything once without recording.** Then the image of the sandbox is there, and you know how long it takes.
2. Start the four parts: the database, the backend, smee and the worker, see [Start everything](setup.md#start-everything).
3. Open these pages in the browser, each in its own tab: the [README](../README.md), the [sample app](https://github.com/rajeev883/build-fixer-sample-app), and http://localhost:3000 if you want to show [Grafana](monitoring.md).
4. Make the letters larger: press Ctrl and `+` in the browser and in VS Code.

**Nobody may see these things:**

- The file `.env`. Close its tab in VS Code.
- The terminal with smee, because it shows your private address. Record only the terminal of the worker.
- The settings pages of the GitHub App, and your key file.
- Emails, chats and messages. Turn on "Do not disturb" in Windows.

## Break the build

Do this in the recording, on the website of the sample app:

1. Open `src/sample_shop/pricing.py` and click the pencil.
2. Change this line:

   ```python
   tax = percent_of(subtotal - discount, settings.tax_percent)
   ```

   to this one:

   ```python
   tax = percent_of(subtotal, settings.tax_percent)
   ```

3. Click **Commit changes**, choose **Create a new branch** and use the title `Simplify the tax calculation`. The title must not say that something is wrong, or it gives the answer away.
4. Click **Propose changes**, and then **Create pull request**.

## What to show and say

| Time | Show | Say |
| --- | --- | --- |
| 0:00 | The top of the README | "When a build fails, a developer reads the log, finds the cause and writes a fix. My agent does this work, and a person approves the result." |
| 0:15 | The diagram | "GitHub sends a signed message to my backend. A worker runs the agent. It reaches GitHub only through my own MCP server." |
| 0:40 | The change in `pricing.py` | "This shop takes off the discount first and then adds the tax. I break that rule." |
| 1:00 | The red checks | "The tests fail, and GitHub tells my backend." |
| 1:10 | The terminal of the worker | "The worker has taken the job. The agent reads the log and the code. Then it runs the tests in a closed container, first without the fix and then with it." |
| 1:35 | The report in the terminal | "Here are the cause, the lines from the log that prove it, and the test results." |
| 1:55 | The new pull request | "The tests prove the fix, so the agent opens a pull request. It can never merge. That is my job." |
| 2:20 | The results in the README | Read the final numbers. "It is not always right, and here are its mistakes." |
| 2:45 | The safety rules in the README | "The sandbox has no internet and no secrets, and the agent may not touch tests or workflow files. Thank you for watching." |

The checks and the agent need a few minutes. Cut out the waiting, and write "waiting time cut" on the screen, so that nobody thinks that it is faster than it is.

If the agent finds no fix this time, that is a real result too. Show it and explain it, or record another run. Do not say that it works every time.

## Afterwards

1. Watch the whole video once and look only for private things from the list above.
2. Close both pull requests of the demo without merging them, and delete their branches.
3. Stop everything: Ctrl+C in each terminal, then `docker compose stop`.
4. Put the link of the video at the top of the README.
