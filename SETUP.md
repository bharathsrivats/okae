# OKAE setup guide

For teachers and partners. No programming. Four steps: buy, fit the cooler, write the card, connect. The finished box makes its own Wi-Fi and needs no internet in the classroom.

## 1. What to buy

**One order:** a Raspberry Pi 5 kit with power supply and active cooler, in the memory size of your edition.

| Edition | What to choose |
|---|---|
| C1 | Raspberry Pi 5, 8 GB, kit with power supply and active cooler |
| C2 | Raspberry Pi 5, 16 GB, kit with power supply and active cooler |

**A typical kit also has:** a 128 GB microSD card, a USB card reader, micro HDMI cables and a case. If the kit does not include the official Raspberry Pi 5 Active Cooler, order it separately.

**Also needed:** a computer to write the card, and a phone or laptop to connect.

Any Raspberry Pi 5 of the right memory with the official Active Cooler and 27 W USB-C supply works equally.

## 2. Fit the Active Cooler, with the power off

The Active Cooler replaces the kit's heat sink and fan. Leave those two in their box.

1. Unplug the power. Work on a dry, non-metal table.
2. Peel the backing paper off the thermal pads under the cooler.
3. Hold the cooler over the board so its two white spring pins line up with the two matching holes. The picture on its box shows which way round.
4. Press both pins down together, evenly, until they click.
5. Plug the fan cable into the socket marked FAN. Push it fully down. If it resists, stop and check which way round it is.
6. Leave it on. Removing it damages the pins and pads.

**The kit's case:** the board goes into it with the Active Cooler fitted, and the lid closes. Leave the case's own fan unplugged, because the Active Cooler uses the board's one fan socket.

Official instructions: [Raspberry Pi Active Cooler product brief](https://datasheets.raspberrypi.com/cooling/raspberry-pi-active-cooler-product-brief.pdf).

## 3. Write the card, on your computer

Card image: **{{IMAGE_LINK}}** (download link supplied with your invitation). Save the file; do not unzip it.

1. Install Raspberry Pi Imager from [raspberrypi.com/software](https://www.raspberrypi.com/software/) and open it.
2. Put the microSD card in the reader and plug it into the computer. **Everything on the card will be erased**, including any system the kit put there.
3. Device: choose Raspberry Pi 5.
4. OS: scroll to the bottom, choose **Use custom**, and pick the downloaded file.
5. Storage: choose the microSD card. Check the name and size.
6. Customisation: change nothing. If the screen appears, choose **Skip customisation**.
7. **Write**, then confirm. Wait for writing and checking to finish, then eject the card.

Official help: [getting started](https://www.raspberrypi.com/documentation/computers/getting-started.html) and [Raspberry Pi Imager](https://www.raspberrypi.com/documentation/computers/imager.html).

## 4. First start and connecting

1. With the power unplugged, push the card into the slot on the Pi. Then plug in the power.
2. Wait at least 5 minutes. The first start sets the box up. Do not unplug it.
3. On a phone or laptop, join the box's Wi-Fi. The box writes its name and password to `OKAE-CREDENTIALS.txt` on the card's boot drive at first start (unplug the box, then read it on a computer). A "no internet" warning is expected.
4. Open a web browser and type the address in full.

- Everyone: `http://192.168.4.1:3000`
- Teachers: `http://192.168.4.1:3000/admin`

**Teachers, first time:** sign in as `teacher` with the password from `OKAE-CREDENTIALS.txt`, set your own password when asked (at least 12 characters, with a letter and a number) and keep it safe, because the box cannot email a reset. Then enter your school's help lines under **Safety contacts**. Student sign-up starts closed: turn on **New student signups** for your class. The library starts empty unless your image includes a curriculum.

## If something does not work

| Problem | What to do |
|---|---|
| The box's Wi-Fi is not in the list | Wait 5 minutes after power-on, then refresh the list. On the very first start, wait longer. |
| The page does not open | Check you are on the box's Wi-Fi, not mobile data. Type the address with `http://` and `:3000`. |
| Answers are very slow | The first new question takes longest. Check that the fan can run and nothing covers it. |
| The box seems stuck | Unplug it, wait 10 seconds, plug it in again and wait 5 minutes. |

Source and documentation: [github.com/bharathsrivats/okae](https://github.com/bharathsrivats/okae)
