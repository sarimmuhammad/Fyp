import google.generativeai as genai

genai.configure(api_key="AIzaSyB2H16lKjxEO4qNGMa_NkeL9PgiSmso3NU")

models = genai.list_models()
for model in models:
    print(model["name"], "-", model.get("description", ""))
