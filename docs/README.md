# docs/

Operating and engineering documents for the repository. The published papers are elsewhere: the
Executive Brief, Whitepaper, Technical Specification and Privacy and Data Posture live in
[`app/static/docs/`](../app/static/docs/), because the running device serves them at `/about`.

| Document | Read it when |
|---|---|
| [`RUNBOOK.md`](RUNBOOK.md) | You install, upgrade, roll back, back up or restore a device, or a safety alert appears and you need to know what to do |
| [`THREAT_MODEL.md`](THREAT_MODEL.md) | You need to know what is defended, by which code and which test, and what is not |
| [`PERSONALIZATION.md`](PERSONALIZATION.md) | You want to know what the tutor adapts to, who controls each lever, and what the device remembers about a student |
| [`BOX_CLONE.md`](BOX_CLONE.md) | You want a second device with exactly the software, model and index of a working one, without reinstalling |
| [`KEY_MANAGEMENT.md`](KEY_MANAGEMENT.md) | You need to know how student data is protected if a device is stolen: Box 3, the encrypted build |

Security policy and reporting: [`../SECURITY.md`](../SECURITY.md). Decisions a deployer makes before
children's data is on a device: [`../deploy/pi/SECURITY_BEFORE_PILOT.md`](../deploy/pi/SECURITY_BEFORE_PILOT.md).
