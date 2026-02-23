    Create a virtual environment:
    bash

    python -m venv env

    (On some systems, use python3 instead of python).
    Activate the environment:
        Windows:
        bash

        .\env\Scripts\activate

        macOS/Linux:
        bash

        source env/bin/activate

    Deactivate:
    bash

    deactivate

     

2. Generate the requirements.txt file
Once you have installed all the necessary packages within your activated virtual environment (using pip install <package-name>), you can generate the requirements file using the pip freeze command. 
bash

pip freeze > requirements.txt

This command redirects the output of pip freeze, which lists installed packages and their versions, into a file named requirements.txt. 
3. Install packages from requirements.txt 
When setting up the project on a new machine or environment, you can install all the listed dependencies with a single command: 
bash

pip install -r requirements.txt
