# Put the Meridian demo online

Use the [Render Blueprint](../render.yaml) for a small, public walkthrough with fictional data. The local Compose stack shares one analyst account and must stay on loopback.

![The public demo entry screen with a short investigation walkthrough](hosted-entry.png)

## Publish and verify

1. Push the reviewed commit to `main`. Open [Meridian checks](https://github.com/sahibsingh1989/financial-product-security/actions/workflows/tests.yml) and confirm the run for that commit passes, including **Test the public image and two isolated visitors over HTTPS**.
2. In [Render Blueprints](https://dashboard.render.com/blueprints), create a Blueprint from `sahibsingh1989/financial-product-security` on `main`. Use the root `render.yaml`. Review the proposed resources before applying. Expect **one Free web service**, no separate database, no persistent disk and no keys. Check account usage and spending limits first. Stop if the plan or charges differ.
3. Let Render supply `PORT` and `RENDER_EXTERNAL_HOSTNAME`. Keep the default HTTPS hostname and a single instance. Leave the container startup command unchanged. Never copy the local `.env`. The image creates a new temporary PostgreSQL cluster at each start. Automatic deploys are off.
4. Wait for the service to become healthy. Check `/ready` for `{"status":"ready"}` and `/config` for `hosted: true` and `provider: "demo"`. If you see a password form, suspend the service and check the selected image.
5. Open the root HTTPS address in a private window and on a phone. Select **Open analyst demo → Simulate large transfer → Confirm transfer → Run investigation**. Check that the $7,500 transfer has two evidence references. Reset and verify the initial $58,883 balance and 37 transactions. Share the root URL only after this passes.

## Repeat the browser check

With Node 24 installed, first open the deployed service and wait for `/ready`. In PowerShell, run the following from the repository root and paste the verified HTTPS address when prompted. The test creates temporary synthetic workspaces. Run it only on a demo you control.

```powershell
npm.cmd --prefix frontend ci
Push-Location frontend
try {
    npx.cmd playwright install chromium
    $env:BASE_URL = Read-Host 'Public HTTPS URL'
    $env:HOSTED_DEMO = '1'
    npm.cmd run test:e2e
} finally {
    Remove-Item Env:HOSTED_DEMO, Env:BASE_URL -ErrorAction SilentlyContinue
    Pop-Location
}
```

## What a visitor can expect

- No signup. Each browser session receives its own simulated ledger and a labeled, deterministic investigation. Tabs in one browser profile share a cookie. Use a separate profile or private window to check isolation.
- Sessions last up to 20 minutes. **Reset demo** replaces the current workspace. Sign-out revokes access. A restart or sleep can end a session earlier.
- [Free service limits](https://render.com/docs/free) include sleep after 15 minutes without traffic. The next visit can take about a minute. Free usage allowances and spending limits apply. No external database or paid AI service is needed.
- This is a small demonstration. A burst of starts can return a busy message. See [security and capacity limits](../SECURITY.md#public-demo). Never enter real financial or personal information.

## Update or take down

Check the latest workflow for the exact commit before manually deploying it. If the new build fails, keep the URL off applications and redeploy the last passing commit or suspend the service in Render. A new instance starts empty. There is no customer data migration or recovery path.
