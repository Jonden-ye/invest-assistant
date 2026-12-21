"""Launch locally. The CLI is optional and needs a deliberate confirmation."""

if __name__ == '__main__':
    import doctor
    doctor.check()
    from view import main
    main(offer_cli=True)
