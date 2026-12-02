from modules.service.movie.clip.editor import Editor

path_params = [
    r"/Users/vito/Downloads/SNOS-419_00001.mp4",
    r"/Users/vito/Downloads/SNOS-419_00002.mp4",
    r"/Users/vito/Downloads/SNOS-419_00003.mp4",
    r"/Users/vito/Downloads/SNOS-419_00004.mp4"
]

Editor(path_params).merge()

print("Done")
