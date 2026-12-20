// SPDX-License-Identifier: GPL-3.0-only
'use strict';
const {crc32,deflateRawSync} = require('node:zlib');
function archive(entries) {
    const locals = [], dir = [];
    let offset = 0;
    for (const [path,body,method=8] of entries) {
        const name = Buffer.from(path), raw=Buffer.from(body);
        const packed = method===8 ? deflateRawSync(raw) : raw;
        const local = Buffer.alloc(30), central = Buffer.alloc(46);
        local.writeUInt32LE(0x04034b50);
        local.writeUInt16LE(20,4);
        local.writeUInt16LE(0x800,6);
        local.writeUInt16LE(method,8);
        local.writeUInt32LE(crc32(raw),14);
        local.writeUInt32LE(packed.length,18);
        local.writeUInt32LE(raw.length,22);
        local.writeUInt16LE(name.length,26);
        central.writeUInt32LE(0x02014b50);
        local.copy(central,6,4);
        central.writeUInt32LE(offset,42);
        locals.push(local,name,packed);
        dir.push(central,name);
        offset += local.length + name.length + packed.length;
    }
    const end=Buffer.alloc(22), index=Buffer.concat(dir);
    end.writeUInt32LE(0x06054b50);
    end.writeUInt16LE(entries.length,8);
    end.writeUInt16LE(entries.length,10);
    end.writeUInt32LE(index.length,12);
    end.writeUInt32LE(offset,16);
    return Buffer.concat([...locals,index,end]);
}

module.exports = archive;
