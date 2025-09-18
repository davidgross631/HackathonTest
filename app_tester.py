import streamlit as st
import requests
from azure.storage.blob import BlobServiceClient
from io import BytesIO
from PIL import Image
from dotenv import load_dotenv
import os

# Load environment variables from .env file
load_dotenv()

# Set your Azure Cognitive Search values
api_key = st.secrets["API_KEY"]
connection_string = st.secrets["CONNECTION_STRING"]
endpoint = "https://admin-copilot-video.search.windows.net"
index_name = "video_index"
api_version = "2023-07-01-Preview"

# Set your Azure Blob Storage connection string and container
container_name = "maidapvideo-frame"
def ask_azure_index(question):
    url = f"{endpoint}/indexes/{index_name}/docs/search?api-version={api_version}"
    headers = {
        "Content-Type": "application/json",
        "api-key": api_key
    }
    data = {
        "search": question,
        "queryType": "simple",
        "top": 1
    }
    response = requests.post(url, headers=headers, json=data)
    response.raise_for_status()
    result = response.json()
    if "value" in result and len(result["value"]) > 0:
        return result["value"][0]
    else:
        return None


def extract_image_name(result):
    """
    Extracts the image filename from the 'video_frame_description' field in the result dict,
    and transforms it from e.g. 'slide_060_0-43-41.png' to 'slide_change_60_at_0-43-41.png'.
    Returns the new image filename as a string, or None if not found.
    """
    desc = result.get("video_frame_description", "")
    for line in desc.splitlines():
        if line.strip().startswith("Image:"):
            original = line.split("Image:")[1].strip()
            # Parse the original filename
            # Example: slide_060_0-43-41.png
            import re
            m = re.match(r"slide_(\d+)_([0-9\-]+)\.png", original)
            if m:
                slide_num = m.group(1).lstrip("0")  # Remove leading zeros
                timestamp = m.group(2)
                new_name = f"slide_change_{slide_num}_at_{timestamp}.png"
                return new_name
            else:
                return original  # fallback to original if pattern doesn't match
    return None

def extract_project_name(result):
    """
    Extracts the project name from the 'project_name' field in the result dict,
    and replaces spaces with underscores.
    Returns the modified project name as a string, or None if not found.
    """
    project_name = result.get("project_name", None)
    if project_name:
        return project_name.replace(" ", "_")
    return None

def fetch_video_from_blob(result, image_name):
    """
    Finds and fetches the video (mp4) from Azure Blob Storage that matches the unique prefix
    derived from the image name (e.g., slide_005_0-01-57).
    Returns the video as bytes, or None if not found.
    """
    import re

    # Extract the unique prefix from the image name
    # image_name example: slide_change_5_at_0-01-57.png
    m = re.match(r"slide_change_(\d+)_at_([0-9\-]+)\.png", image_name)
    if not m:
        return None
    slide_num = m.group(1)
    timestamp = m.group(2)
    # Pad slide number with zeros to 3 digits
    slide_num_padded = str(slide_num).zfill(3)
    video_prefix = f"slide_{slide_num_padded}_{timestamp}"

    # Get the project folder
    project_folder = extract_project_name(result)
    if project_folder:
        search_prefix = f"{project_folder}/{video_prefix}"
    else:
        search_prefix = video_prefix

    # Connect to blob service
    blob_service_client = BlobServiceClient.from_connection_string(connection_string)
    container_client = blob_service_client.get_container_client(container_name)

    # List blobs with the prefix and find the first .mp4
    blobs = container_client.list_blobs(name_starts_with=search_prefix)
    for blob in blobs:
        if blob.name.endswith(".mp4"):
            blob_client = blob_service_client.get_blob_client(container=container_name, blob=blob.name)
            stream = blob_client.download_blob()
            return stream.readall()  # Return video bytes

    return None  # No matching video found

def fetch_image_from_blob(result, image_name):
    """
    Fetches the image from Azure Blob Storage, looking inside the folder named after the project.
    """
    project_folder = extract_project_name(result)
    if project_folder:
        blob_path = f"{project_folder}/{image_name}"
    else:
        blob_path = image_name  # fallback if project name is missing

    blob_service_client = BlobServiceClient.from_connection_string(connection_string)
    blob_client = blob_service_client.get_blob_client(container=container_name, blob=blob_path)
    stream = blob_client.download_blob()
    image_data = stream.readall()
    return Image.open(BytesIO(image_data))

# Streamlit UI
st.title("Azure Video Search and Image Viewer")

user_question = st.text_input("Enter your question:")

if user_question:
    with st.spinner("Searching..."):
        result = ask_azure_index(user_question)
    if result:
        st.subheader("Answer")
        st.write(result.get("video_frame_description", "No description found."))

        image_name = extract_image_name(result)
        if image_name:
            st.subheader("Related Image")
            try:
                image = fetch_image_from_blob(result, image_name)
                st.image(image, caption=image_name)
            except Exception as e:
                st.error(f"Could not fetch image: {e}")
        else:
            st.info("No image found in the answer.")

        video = fetch_video_from_blob(result, image_name)
        if video:
            st.subheader("Related Video")
            st.video(video)
        else:
            st.info("No video found for the related image.")
    else:
        st.warning("No results found.")
