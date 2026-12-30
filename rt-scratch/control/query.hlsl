// SPDX-License-Identifier: GPL-3.0-or-later
RaytracingAccelerationStructure scene : register(t0);
StructuredBuffer<uint> counts : register(t1);
RWStructuredBuffer<uint4> outputHits : register(u0);
cbuffer Samples : register(b0) { uint groups; };

[RootSignature("SRV(t0),SRV(t1),UAV(u0),RootConstants(num32BitConstants=1,b0)")]
[numthreads(32, 1, 1)]
void main(uint3 dispatch : SV_DispatchThreadID)
{
    uint id = 0;
    uint p = dispatch.x;
    bool miss = false;
    while (id < groups)
    {
        uint n = counts[id];
        if (p <= n)
        {
            miss = (p == n);
            p = min(p, n - 1);
            break;
        }
        p -= n + 1;
        id++;
    }
    if (id >= groups) return;
    float x = 2 * (p % 256) + (miss ? 1.25f : 0.25f);
    float y = 4096 * id + 2 * (p / 256) + 0.25f;
    RayDesc ray;
    ray.Origin = float3(x, y, 0);
    ray.Direction = float3(0, 0, 1);
    ray.TMin = 0;
    ray.TMax = 128;
    RayQuery<RAY_FLAG_FORCE_OPAQUE> q;
    q.TraceRayInline(scene, RAY_FLAG_NONE, 0xff, ray);
    while (q.Proceed()) {}
    uint4 result = uint4(0xdeadcafe, 0, 0, 0);
    if (q.CommittedStatus() == COMMITTED_TRIANGLE_HIT)
    {
        result = uint4(0xc0ffee, q.CommittedInstanceID(), q.CommittedPrimitiveIndex(),
                       asuint(q.CommittedRayT()));
    }
    outputHits[dispatch.x] = result;
}
