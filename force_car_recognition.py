import os

CARS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "openpilot", "selfdrive", "car", "top_tmp")
ALL_CARS = os.path.join(CARS_DIR, "AllCars")
CARS = os.path.join(CARS_DIR, "Cars")

# TOP: the car list for the car model selector, from AllCars (launch_chffrplus.sh). Read first, then replace Cars in one
# step: opening Cars for writing first emptied the list whenever AllCars was missing or unreadable
try:
  with open(ALL_CARS) as f:
    cars = f.read()
except OSError as e:
  print(f"force_car_recognition: keeping the car list, {e}")
else:
  tmp = CARS + ".tmp"
  with open(tmp, "w") as f:
    f.write(cars + "\n")
  os.replace(tmp, CARS)
