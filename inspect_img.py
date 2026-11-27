from PIL import Image

img = Image.open(r"C:\Users\sonuk\.gemini\antigravity\brain\e25479dc-5e36-4b01-a964-d2174da4e118\.user_uploaded\media_1793986747840_c196dbc8.png")
print("User screenshot dimensions:", img.size)
print("Image mode:", img.mode)

