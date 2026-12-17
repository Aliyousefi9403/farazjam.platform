Faraz Jam - automatic label printing (TE200, 60 x 40 mm)

How it works
  New order typed in the platform  ->  Office-watch.bat (office PC) draws each label
  ->  label file in the shared folder \\192.168.1.150\Salon\FJ-Print
  ->  Sony-watch.bat (Sony laptop, TE200 on USB) prints it  ->  file moved to FJ-Print\printed
  Nothing is installed anywhere. The platform and Sepidar are not changed.

Sony laptop (printer)
  1. Copy this "printing" folder to the Sony (e.g. C:\FarazJam\printing).
  2. TE200 driver: paper/stock 60 x 40 mm.
  3. Double-click Sony-test.bat -> one TEST label must come out. (First time it may ask
     which printer: type the number of the TE200.)
  4. Double-click Sony-watch.bat and leave it open all day.
  Labels are sent in the printer's own language (TSPL) with the exact size and gap.
  New roll, red light or labels across the gap: run Sony-calibrate.bat once.
  Label size other than 60 x 40: create sony-label.txt with "width height gap" in mm.

Office PC (runs the platform, C:\farazjam.platform-main)
  1. Double-click printing\Office-test.bat -> the Sony prints a second TEST label.
  2. Double-click printing\Office-watch.bat and leave it open next to start-server.bat.
     From now on every new order prints its labels by itself (one label per piece).
  Reprint one order: printing\Office-reprint-order.bat

If the folder is somewhere else, edit print-settings.json (office) and create
sony-folder.txt with the folder path (Sony). Failed labels go to FJ-Print\failed.
