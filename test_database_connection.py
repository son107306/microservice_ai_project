def main():
    from shared.database import engine, Base

    print("Engine:", engine)
    print("Base:", Base)
    print("Database configuration loaded successfully")


if __name__ == "__main__":
    main()
