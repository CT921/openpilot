import os

CARS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "openpilot", "selfdrive", "car", "top_tmp")
filenames = [os.path.join(CARS_DIR, "AllCars")]

with open(os.path.join(CARS_DIR, "Cars"), 'w') as outfile:
  for names in filenames:
    with open(names) as infile:
      outfile.write(infile.read())
    outfile.write("\n")
