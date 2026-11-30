# Generic top-level launcher for Pterodactyl/Docker runtime templates.
# For a full Docker Image, prefer the Dockerfile under deploy/container/.
from deploy.container.entrypoint import main

if __name__ == "__main__":
    main()
