#import <Foundation/Foundation.h>
#import <IOBluetooth/IOBluetooth.h>
#import <dispatch/dispatch.h>
#import <unistd.h>

@interface HubLink : NSObject <IOBluetoothRFCOMMChannelDelegate>
@property(nonatomic, strong) IOBluetoothDevice *device;
@property(nonatomic, strong) IOBluetoothRFCOMMChannel *channel;
@property(nonatomic, strong) dispatch_source_t input;
@end

@implementation HubLink
- (void)fail:(NSString *)message status:(IOReturn)status {
    fprintf(stderr, "%s (0x%x)\n", message.UTF8String, status);
    exit(1);
}
- (void)sdpQueryComplete:(IOBluetoothDevice *)device status:(IOReturn)status {
    if (status != kIOReturnSuccess) [self fail:@"Bluetooth service discovery failed" status:status];
    IOBluetoothRFCOMMChannel *channel = nil;
    IOReturn result = [device openRFCOMMChannelAsync:&channel withChannelID:1 delegate:self];
    if (result != kIOReturnSuccess) [self fail:@"Cannot open hub RFCOMM channel" status:result];
    self.channel = channel;
}
- (void)rfcommChannelOpenComplete:(IOBluetoothRFCOMMChannel *)channel status:(IOReturn)status {
    if (status != kIOReturnSuccess) [self fail:@"Hub RFCOMM connection failed" status:status];
    const char ready[] = "TRAIN_HUB_READY\r";
    write(STDOUT_FILENO, ready, sizeof(ready) - 1);
    self.input = dispatch_source_create(DISPATCH_SOURCE_TYPE_READ, STDIN_FILENO, 0, dispatch_get_main_queue());
    dispatch_source_set_event_handler(self.input, ^{
        uint8_t bytes[1024];
        ssize_t count = read(STDIN_FILENO, bytes, sizeof(bytes));
        if (count <= 0) { [self.channel closeChannel]; exit(0); }
        UInt16 mtu = [self.channel getMTU];
        if (!mtu) [self fail:@"Invalid Bluetooth MTU" status:kIOReturnError];
        for (ssize_t offset = 0; offset < count;) {
            UInt16 length = (UInt16)MIN((ssize_t)mtu, count - offset);
            IOReturn result = [self.channel writeSync:bytes + offset length:length];
            if (result != kIOReturnSuccess) [self fail:@"Bluetooth write failed" status:result];
            offset += length;
        }
    });
    dispatch_resume(self.input);
}
- (void)rfcommChannelData:(IOBluetoothRFCOMMChannel *)channel data:(void *)data length:(size_t)length {
    const uint8_t *bytes = data;
    while (length) {
        ssize_t written = write(STDOUT_FILENO, bytes, length);
        if (written <= 0) exit(1);
        bytes += written;
        length -= (size_t)written;
    }
}
- (void)rfcommChannelClosed:(IOBluetoothRFCOMMChannel *)channel {
    fprintf(stderr, "Hub Bluetooth connection closed.\n");
    exit(1);
}
@end

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        if (argc != 2) { fprintf(stderr, "Expected a Bluetooth address.\n"); return 2; }
        __attribute__((objc_precise_lifetime)) HubLink *link = [HubLink new];
        link.device = [IOBluetoothDevice deviceWithAddressString:[NSString stringWithUTF8String:argv[1]]];
        if (!link.device) { fprintf(stderr, "Hub not found in macOS Bluetooth devices.\n"); return 1; }
        IOReturn connectResult = [link.device openConnection];
        if (connectResult != kIOReturnSuccess) [link fail:@"Cannot connect to hub" status:connectResult];
        IOReturn result = [link.device performSDPQuery:link];
        if (result != kIOReturnSuccess) [link fail:@"Cannot start Bluetooth service discovery" status:result];
        [[NSRunLoop mainRunLoop] run];
    }
    return 0;
}
