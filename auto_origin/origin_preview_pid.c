#include <Origin.h>

// Executed inside the private Origin COM server, never in the Python worker.
double auto_origin_preview_pid()
{
    return (double)GetCurrentProcessId();
}
