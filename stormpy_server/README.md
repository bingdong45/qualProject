## Docker network between dockers (Stormpy - Flask - and potentially React)
- Write ``docker-compose.yml`` and run ``docker-compose up --build``
- When wanting to rebuild after making significant changes, run ``docker-compose down``

## Model checker installation
- Storm binary and Stormpy (Python wrapper for Storm) can both be installed through docker images:
    - [Storm](https://www.stormchecker.org/documentation/obtain-storm/docker.html)
    - [Stormpy](https://hub.docker.com/r/movesrwth/stormpy)
- when ``docker pull``, no need to ``docker build`` but just ``docker run``
    - Storm: ``docker run --mount type=bind,source="$(pwd)",target=/data -w /opt/storm/build/bin --rm -it --name storm movesrwth/storm:stable``, after ``cd``-ing into the parent, backend folder (for me named: ``backend``)
    - Stormpy: ``docker run movesrwth/stormpy:stable``
        - to confirm installation: ``docker run -it movesrwth/stormpy:stable bash`` then ``storm --version && python3 -c "import stormpy; print('stormpy OK:', stormpy.__version__)"``