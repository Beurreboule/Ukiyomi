/* macOS: the program inside Ukiyomi.app (built by make_mac_launcher.sh).

   It runs Python *inside this process* (the Python of the project's .venv, loaded as a library), instead of
   starting the python command: the process that reads the screen is then Ukiyomi.app itself, and macOS asks
   the Screen Recording permission for "Ukiyomi" only. (Homebrew's python starts again as its own app,
   Python.app, which would need the permission too, and for every Python script of the Mac.)

   The project folder is read from Contents/Resources/project_folder.txt; Ukiyomi runs from there, in place,
   with "python -m ukiyomi run" (other arguments given to this program replace "run": `Ukiyomi diagnose`).
*/
#include <Python.h>

#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static void cut_path(char *path, int levels) {   /* removes the last `levels` components of a path */
    while (levels-- > 0) {
        char *slash = strrchr(path, '/');
        if (slash == NULL) return;
        *slash = '\0';
    }
}

static int fail(PyConfig *config, PyStatus status) {
    PyConfig_Clear(config);
    if (PyStatus_IsExit(status)) return status.exitcode;
    Py_ExitStatusException(status);   /* prints the error, never returns */
    return 1;
}

int main(int argc, char **argv) {
    /* .../Ukiyomi.app/Contents/MacOS/Ukiyomi -> the app, and its Resources folder */
    char exe[PATH_MAX], app[PATH_MAX], config_file[PATH_MAX + 64], root[PATH_MAX], python[PATH_MAX + 32];
    uint32_t size = sizeof(exe);
    if (_NSGetExecutablePath(exe, &size) != 0 || realpath(exe, app) == NULL) {
        fprintf(stderr, "Ukiyomi: cannot find its own program\n");
        return 1;
    }
    cut_path(app, 3);
    snprintf(config_file, sizeof(config_file), "%s/Contents/Resources/project_folder.txt", app);

    FILE *f = fopen(config_file, "r");
    if (f == NULL || fgets(root, sizeof(root), f) == NULL) {
        fprintf(stderr, "Ukiyomi: %s missing: rebuild the app (sh packaging/make_mac_launcher.sh)\n", config_file);
        return 1;
    }
    fclose(f);
    root[strcspn(root, "\r\n")] = '\0';
    snprintf(python, sizeof(python), "%s/.venv/bin/python", root);
    if (chdir(root) != 0 || access(python, X_OK) != 0) {
        fprintf(stderr, "Ukiyomi: no %s: the project folder moved? rebuild the app\n", python);
        return 1;
    }
    setenv("UKIYOMI_APP", app, 1);   /* Settings › Open Ukiyomi at login opens this app */

    PyConfig config;
    PyConfig_InitPythonConfig(&config);
    config.parse_argv = 0;           /* "run" is Ukiyomi's argument, not Python's */
    /* the .venv's python as sys.executable: Python finds the .venv (pyvenv.cfg) and its packages from it */
    PyStatus status = PyConfig_SetBytesString(&config, &config.executable, python);
    if (PyStatus_Exception(status)) return fail(&config, status);
    status = PyConfig_SetBytesString(&config, &config.program_name, python);
    if (PyStatus_Exception(status)) return fail(&config, status);
    status = PyConfig_SetString(&config, &config.run_module, L"ukiyomi");
    if (PyStatus_Exception(status)) return fail(&config, status);

    char *run_args[] = {argv[0], "run"};
    status = argc > 1 ? PyConfig_SetBytesArgv(&config, argc, argv) : PyConfig_SetBytesArgv(&config, 2, run_args);
    if (PyStatus_Exception(status)) return fail(&config, status);

    status = Py_InitializeFromConfig(&config);
    if (PyStatus_Exception(status)) return fail(&config, status);
    PyConfig_Clear(&config);
    return Py_RunMain();
}
