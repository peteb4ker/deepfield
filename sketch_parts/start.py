# deepfield sketch part: boot(), loop() and the dry run. The bundle ends here.
# Bundled after sketch.py by bench/bundle.py into the one file the board runs: it shares
# sketch.py's names and imports, and imports nothing itself.

def boot():
    routing.update(load_routing())
    cv_inputs[:] = load_inputs()
    apply_cv_input(0)
    apply_cv_input(1)
    send_all(boot_messages(PAD_SOUND, LEAD_SOUND, TEMPO_BPM, routing))
    load_tables()      # after the boot sounds, which play meanwhile, and before a program change can arrive
    listen_for_program_changes()
    listen_for_overload()
    follow_clock()
    try:
        rig[0] = start_panel()
    except Exception as e:
        print('panel unavailable:', e)
    timer[0] = start_timer()


def loop(tick):
    last_tick[0], last_tick[1] = tick, now_ms()
    if timer[0] is None:
        service()



def dry_run():
    """push.sh, on the compiled file under another name: build every message, start nothing. The live
    sketch keeps the sound, the panel, the timer and the MIDI callback."""
    for pad in PADS:
        for lead in LEADS:
            boot_messages(pad, lead)
    print('dry run ok:', VERSION)


if __name__ in ('sketch', 'sketch_core', 'sketch_good'):   # the firmware's import: directly, or compiled through board/sketch.py (sketch_good: the last version that ran)
    boot()
else:                          # anything else ('__main__', push.sh's 'sketch_dry'): the push's dry run
    dry_run()
