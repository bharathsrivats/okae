# OKAE Tutor: Quick Start

For a device that arrives ready to use. It needs no internet and no installation. Follow the steps in order; each one says what you should see.

**Before you begin, find the credentials card.** Every device has its own Wi-Fi name, Wi-Fi password and teacher password, printed on the sticker or card that came with it. If the card is missing, take the microSD card out, put it in any computer, and open the file `OKAE-CREDENTIALS.txt`.

There are two ways to use the device. Use either, or both at once.

| | What you need | Best for |
|---|---|---|
| **A. TV or monitor** | HDMI cable and USB keyboard | One classroom station. No phone or laptop needed |
| **B. Phone, tablet or laptop** | Any device with Wi-Fi | Several students at once, and the teacher's console |

## Option A: plug into a TV or monitor

1. Connect the HDMI cable from the screen to the device and plug a **USB keyboard** into the device. Do this before switching on.
2. Plug in the power. The small fan spins; that is normal and required.
3. Wait about 2 minutes.

**You should see** the tutor full screen, with no desktop and no browser bar. Start typing.

If you connected the screen after the device was already on, wait up to five minutes: the device looks for a screen every five minutes and shows the tutor by itself.

Go to step 4.

## Option B: connect over Wi-Fi

### 1. Plug it in

Connect the power supply and wait about 2 minutes. The small fan spins; that is normal and required.

### 2. Join the device's Wi-Fi

Open **Wi-Fi settings** on your phone, tablet or laptop and join:

| | |
|---|---|
| **Network name** | `AI-Tutor-XXXX` (the four characters are unique to your device; see the card) |
| **Password** | the 10-character password on the card |

**You should see** your phone connected to `AI-Tutor-XXXX`. It may warn "no internet". That is expected: the tutor runs entirely on the device in front of you, and nothing is sent anywhere.

Each device has its own name and password, so one device's password never opens another, and two devices in the same room do not clash.

### 3. Open the tutor

Open a web browser and go to:

### `http://192.168.4.1:3000`

Type it exactly, including `http://` and `:3000`.

**You should see** the tutor's first page, with a list of students.

## 4. Teacher: first sign-in

Select **Teacher** in the menu, then sign in with:

| | |
|---|---|
| **Name** | `teacher` |
| **Password** | the 12-character teacher password on the card |

**You should see** a page asking you to set your own password. The console stays locked until you do. Choose at least 12 characters with at least one letter and one number; a phrase such as `blue kettle river 7` works well.

Keep this password safe. The device is offline and has no email, so there is no "forgot password".

Then, in the console:

1. On the card **Is everything working?**, press **Check the system**. It takes about a minute. **You should see** each line pass. On a new device the **Backups** line reads `No automatic backup has been made yet.`; that one is expected.
2. Under **Safety contacts**, enter your school's help lines and a trusted adult. A child in distress is shown these.

## 5. Try it as a student

Go back to the first page and pick any of the **10 demo students** already loaded (for example *Nakato Achieng*, *Okello Ssemwanga*, *Aanya Mehta*).

**Every demo student's PIN is `1234`.**

Ask something from the curriculum, for example:

- *Why does ice float on water?*
- *What is photosynthesis?*
- *Explain Newton's second law.*

**You should see** the answer appear a few words at a time, with **source links** underneath (NCERT, OpenStax, CK-12, Wikipedia). Those are the textbook pages the answer came from.

**The first new question takes about a minute** while the device reads the relevant textbook pages. Repeat and follow-up questions are faster. For a quick answer without the textbooks, add `#fast` to the question; it comes back in about 30 seconds, is labeled general knowledge, and carries no source links. The device answers one question at a time, so a student whose classmate is ahead sees a waiting message first.

**Demo tip:** ask your demonstration questions once before your audience arrives, so the device is warm.

## 6. When you are ready for a real class

The 10 demo students are temporary examples. Remove them and let your own students sign up:

1. Sign in as the teacher.
2. Press **Show advanced settings**.
3. Find **Start a new class** and press **Reset registration**, then confirm.

**You should see** the demo students gone from the first page, and sign-up open. This cannot be undone.

Each student now goes to the same address, enters **their own name and a four-digit PIN they choose**, and starts learning. Their work is saved to their own account. A student who forgets the PIN asks the teacher, who can reset it from the console.

Before the first real lesson, press **Show advanced settings** and under **Backup & restore** press **Download backup**. Choose a passphrase you will not lose and keep the file somewhere other than the device. The device also saves an encrypted copy by itself once a week, but that copy lives on the same card.

## What the teacher can see

From the **teacher console**:

- Every student's chats, progress and quiz results
- Which topics the class struggles with
- Safety alerts: the tutor flags anything concerning a child says. An open console checks for new alerts every 30 seconds and shows the count on the page and in the browser tab

From **Activity & Sign-in Log** (`http://192.168.4.1:3000/admin/activity`):

- Who signed in, when, and from which device
- How much each student uses the tutor (sessions today, questions asked)
- Other teacher accounts' sign-ins and actions

A student who stops clicking and typing is signed out after 15 minutes; the chat is saved and the student signs back in with the PIN. A quiet teacher console stays signed in for a school day (8 hours).

## If something goes wrong

| Problem | What to do |
|---|---|
| The `AI-Tutor-XXXX` network is not in the list | Wait three full minutes after power-on, then refresh the Wi-Fi list |
| The page loads but sign-in fails | Check the phone is on the `AI-Tutor-XXXX` Wi-Fi and not on mobile data |
| The teacher password is refused | Read it again from the card: it has no `0`, `O`, `1`, `l` or `I` |
| Answers are very slow | Normal for the first answer. Check the fan is running and the vents are clear |
| The device seems stuck | Unplug it, wait 10 seconds, plug it back in, wait 2 minutes |
| The TV stays black or shows text | Check the HDMI cable, then wait five minutes (the device looks for a screen every five minutes). Or switch the device off and on with the cable already connected |
| Typing does nothing on the TV | Check the USB keyboard is plugged directly into the device |
| The microphone does not work on a phone | Expected. Phone browsers allow the microphone only on a secure page; voice input works on the device's own screen |

**Keep the cooler attached and the vents clear.** Without it the device slows down sharply.

## Good to know

- **Nothing leaves the device.** No internet, no cloud, no outside accounts. All student data stays on the card inside, and the student database is encrypted.
- **It never needs to be online.** The curriculum is already loaded (NCERT, OpenStax, CK-12, Project Gutenberg, offline Wikipedia).
- **The credentials file is plain text.** Once you have recorded the passwords somewhere safe, ask your technician to delete `OKAE-CREDENTIALS.txt` from the card.
- **The tutor is for schoolwork.** It answers from the textbooks and shows its sources. Asked for the latest winner or the newest product, it says plainly that an offline tutor cannot know.
