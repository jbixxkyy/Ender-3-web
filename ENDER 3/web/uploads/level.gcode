G28 ; Home all axes
G90 ; Absolute positioning
G1 Z10 F3000

; Front Left
G1 X30 Y30 Z0.2 F3000
M25 Adjust FRONT-LEFT screw and press to continue

; Front Right
G1 X200 Y30 Z0.2 F3000
M25 Adjust FRONT-RIGHT screw and press to continue

; Back Right
G1 X200 Y200 Z0.2 F3000
M25 Adjust BACK-RIGHT screw and press to continue

; Back Left
G1 X30 Y200 Z0.2 F3000
M25 Adjust BACK-LEFT screw and press to continue

; Center Check
G1 X115 Y115 Z0.2 F3000
M25 Check CENTER and press to finish

G1 Z10 F3000
